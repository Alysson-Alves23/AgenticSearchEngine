package dev.agentvisibility.workflow.application;

import dev.agentvisibility.analysis.application.AnalysisClient;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchDetail;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchSummary;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisContextEntity;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisContextReference;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisProfile;
import dev.agentvisibility.analysis.application.AnalysisClient.CreateAnalysisBatchCommand;
import dev.agentvisibility.analysis.application.AnalysisClient.CreateAnalysisContextCommand;
import dev.agentvisibility.analysis.application.AnalysisClientException;
import dev.agentvisibility.probe.application.ProbeRepository.Submission;
import dev.agentvisibility.probe.application.ProbeService;
import dev.agentvisibility.probe.domain.ProbeSpecification;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.Json;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.CaptureProgress;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.CaptureWorkItem;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.ExecutionWork;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.ProtocolVariantSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.TargetSnapshot;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class ApplicationExecutionOrchestrator {
  private static final String CONTEXT_SCHEMA_VERSION = "analysis-context/1.0";
  private final ExecutionOrchestrationRepository executions;
  private final ProbeService probes;
  private final AnalysisClient analysis;
  private final Json json;

  public ApplicationExecutionOrchestrator(
      ExecutionOrchestrationRepository executions,
      ProbeService probes,
      AnalysisClient analysis,
      Json json) {
    this.executions = executions;
    this.probes = probes;
    this.analysis = analysis;
    this.json = json;
  }

  public boolean advanceOne(ExecutionOrchestrationPolicy policy) {
    var pending = executions.nextReady();
    if (pending.isEmpty()) return false;
    ExecutionWork execution = pending.get();
    try {
      switch (execution.status()) {
        case CREATED, QUEUED -> initialize(execution);
        case CAPTURING -> capture(execution, policy);
        case ANALYZING -> analyze(execution);
        default -> throw new IllegalStateException("Execution is not orchestratable");
      }
    } catch (AnalysisClientException failure) {
      executions.defer(
          execution.id(),
          "ANALYSIS_" + failure.kind().name(),
          policy.retryDelay(execution.orchestrationAttempts()));
    } catch (ApiException failure) {
      executions.defer(
          execution.id(),
          "CAPTURE_PRECONDITION_UNAVAILABLE",
          policy.retryDelay(execution.orchestrationAttempts()));
    } catch (IllegalArgumentException failure) {
      executions.fail(execution.id(), "ORCHESTRATION_CONTRACT_ERROR");
    } catch (RuntimeException failure) {
      executions.defer(
          execution.id(),
          "ORCHESTRATION_TRANSIENT_ERROR",
          policy.retryDelay(execution.orchestrationAttempts()));
    }
    return true;
  }

  private void initialize(ExecutionWork execution) {
    String requestId = requestId(execution.id(), "context");
    if (!"ok".equals(analysis.readiness(requestId).status())) {
      throw new IllegalStateException("Analysis service is not ready");
    }
    ExecutionConfiguration configuration = configuration(execution);
    List<AnalysisContextEntity> entities =
        configuration.entities().stream()
            .map(
                entity ->
                    new AnalysisContextEntity(
                        entity.entityId(),
                        entity.canonicalName(),
                        entity.aliases(),
                        entity.domains()))
            .toList();
    AnalysisContextReference context =
        analysis.createContext(
            new CreateAnalysisContextCommand(
                CONTEXT_SCHEMA_VERSION, configuration.locale().language(), entities),
            requestId);
    if (!CONTEXT_SCHEMA_VERSION.equals(context.schemaVersion())) {
      throw new IllegalArgumentException("Analysis context schema differs from request");
    }
    executions.startCapturing(execution.id(), context);
  }

  private void capture(ExecutionWork execution, ExecutionOrchestrationPolicy policy) {
    var planned = executions.nextPlannedItem(execution.id());
    if (planned.isPresent()) {
      CaptureWorkItem item = planned.get();
      Submission submission =
          probes.submit(captureKey(execution.id(), item.id()), specification(execution, item));
      executions.attachCapture(execution.id(), item.id(), submission);
      return;
    }

    CaptureProgress progress = executions.refreshCapture(execution.id());
    if (progress.terminalWithoutRun() > 0) {
      executions.fail(execution.id(), "CAPTURE_TERMINAL_WITHOUT_RUN");
      return;
    }
    if (!progress.readyForAnalysis(execution.logicalSamples())) return;
    if (execution.analysisContextId() == null || execution.analysisContextSha256() == null) {
      throw new IllegalArgumentException("Execution has no immutable analysis context");
    }

    ExecutionConfiguration configuration = configuration(execution);
    String externalId = analysisExternalId(execution.id());
    AnalysisBatchSummary batch =
        analysis.createBatch(
            new CreateAnalysisBatchCommand(
                externalId,
                execution.analysisContextId(),
                execution.analysisContextSha256(),
                progress.selectedRunIds(),
                new AnalysisProfile(
                    configuration.analysisProfile().schemaVersion(),
                    configuration.analysisProfile().analyzers()),
                policy.analysisMaxAttempts()),
            requestId(execution.id(), "analysis-submit"));
    if (!externalId.equals(batch.externalExecutionId())
        || batch.totalItems() != execution.logicalSamples()) {
      throw new IllegalArgumentException("Analysis batch does not match execution");
    }
    executions.bindAnalysisBatch(execution.id(), batch);
  }

  private void analyze(ExecutionWork execution) {
    if (execution.analysisBatchId() == null) {
      throw new IllegalArgumentException("Analyzing execution has no batch");
    }
    AnalysisBatchDetail batch =
        analysis.getBatch(
            execution.analysisBatchId(), requestId(execution.id(), "analysis-status"));
    if (!execution.analysisBatchId().equals(batch.analysisBatchId())
        || !analysisExternalId(execution.id()).equals(batch.externalExecutionId())
        || batch.totalItems() != execution.logicalSamples()) {
      throw new IllegalArgumentException("Analysis batch status differs from execution");
    }
    executions.applyAnalysisBatch(execution.id(), batch);
  }

  private ProbeSpecification specification(ExecutionWork execution, CaptureWorkItem item) {
    ExecutionConfiguration configuration = configuration(execution);
    TargetSnapshot target = json.read(item.targetSnapshotJson(), TargetSnapshot.class);
    ProtocolVariantSnapshot protocol =
        json.read(item.protocolVariantSnapshotJson(), ProtocolVariantSnapshot.class);
    return new ProbeSpecification(
        item.queryRevisionId(),
        List.of(
            new ExecutionTarget(
                target.provider(),
                target.surface(),
                target.requestedModel(),
                target.credentialProfileId())),
        1,
        new ProbeSpecification.Protocol(
            protocol.protocolKey(),
            protocol.version(),
            protocol.instructions(),
            ProbeSpecification.SearchMode.valueOf(protocol.webSearch()),
            protocol.maxOutputTokens()),
        new ProbeSpecification.LocaleContext(
            configuration.locale().language(),
            configuration.locale().country(),
            configuration.locale().timezone(),
            configuration.locale().city(),
            configuration.locale().region()));
  }

  private ExecutionConfiguration configuration(ExecutionWork execution) {
    return json.read(execution.configurationJson(), ExecutionConfiguration.class);
  }

  private static String captureKey(UUID executionId, UUID itemId) {
    return "execution:" + executionId + ":item:" + itemId + ":capture-v1";
  }

  private static String analysisExternalId(UUID executionId) {
    return "execution:" + executionId + ":analysis-v1";
  }

  private static String requestId(UUID executionId, String operation) {
    return "execution-" + executionId + "-" + operation;
  }
}
