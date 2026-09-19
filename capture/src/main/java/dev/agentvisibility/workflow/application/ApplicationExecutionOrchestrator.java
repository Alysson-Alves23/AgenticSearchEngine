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
    var pending = executions.nextReady(policy.leaseDuration());
    if (pending.isEmpty()) return false;
    ExecutionWork execution = pending.get();
    try {
      switch (execution.status()) {
        case CREATED, QUEUED -> initialize(execution);
        case CAPTURING -> capture(execution, policy);
        case ANALYZING -> analyze(execution);
        case FINALIZING -> finalizeExecution(execution);
        default -> throw new IllegalStateException("Execution is not orchestratable");
      }
    } catch (AnalysisClientException failure) {
      boolean permanent = failure.kind() == AnalysisClientException.Kind.INVALID_RESPONSE
          || (failure.status() != null && failure.status() >= 400 && failure.status() < 500
              && failure.status() != 408 && failure.status() != 429);
      retryOrFail(execution, policy, "ANALYSIS_" + failure.kind().name(), permanent);
    } catch (ApiException failure) {
      retryOrFail(execution, policy, "CAPTURE_PRECONDITION_UNAVAILABLE",
          failure.status() < 500 && failure.status() != 408 && failure.status() != 429);
    } catch (IllegalArgumentException | NullPointerException failure) {
      executions.fail(execution.id(), execution.claimToken(), "ORCHESTRATION_CONTRACT_ERROR");
    } catch (RuntimeException failure) {
      retryOrFail(execution, policy, "ORCHESTRATION_TRANSIENT_ERROR", false);
    } finally {
      executions.release(execution.id(), execution.claimToken());
    }
    return true;
  }

  private void retryOrFail(ExecutionWork execution, ExecutionOrchestrationPolicy policy,
      String code, boolean permanent) {
    if (permanent || execution.orchestrationAttempts() + 1 >= policy.maxAttempts()) {
      executions.fail(execution.id(), execution.claimToken(), code);
    } else {
      executions.defer(execution.id(), execution.claimToken(), code,
          policy.retryDelay(execution.orchestrationAttempts()));
    }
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
    executions.startCapturing(execution.id(), execution.claimToken(), context);
  }

  private void capture(ExecutionWork execution, ExecutionOrchestrationPolicy policy) {
    var planned = executions.nextPlannedItem(execution.id(), execution.claimToken());
    if (planned.isPresent()) {
      CaptureWorkItem item = planned.get();
      Submission submission =
          probes.submit(captureKey(execution.id(), item.id()), specification(execution, item));
      executions.attachCapture(execution.id(), execution.claimToken(), item.id(), submission);
      return;
    }

    CaptureProgress progress = executions.refreshCapture(execution.id(), execution.claimToken());
    if (progress.queued() > 0 || progress.running() > 0) return;
    if (progress.selectedRunIds().isEmpty()) {
      executions.fail(
          execution.id(),
          execution.claimToken(),
          progress.terminalWithoutRun() > 0
              ? "CAPTURE_ITEMS_FAILED"
              : "CAPTURE_TERMINAL_WITHOUT_RUN");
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
        || batch.totalItems() != progress.selectedRunIds().size()) {
      throw new IllegalArgumentException("Analysis batch does not match execution");
    }
    executions.bindAnalysisBatch(execution.id(), execution.claimToken(), batch);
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
    executions.applyAnalysisBatch(execution.id(), execution.claimToken(), batch);
  }

  private void finalizeExecution(ExecutionWork execution) {
    var items = executions.finalizationItems(execution.id(), execution.claimToken());
    if (items.size() != execution.logicalSamples()) {
      throw new IllegalArgumentException("Execution item count differs from immutable plan");
    }
    long completed = items.stream().filter(item -> "COMPLETED".equals(item.status())
        && item.consolidatedAnalysisId() != null).count();
    if (completed != items.size()) {
      executions.failAnalysis(execution.id(), execution.claimToken(), completed > 0);
      return;
    }
    var scopes = new java.util.LinkedHashMap<ExecutionOrchestrationRepository.MetricScopeKey, java.util.List<UUID>>();
    for (var item : items) {
      var keys = List.of(
          new ExecutionOrchestrationRepository.MetricScopeKey("OVERALL", null, null),
          new ExecutionOrchestrationRepository.MetricScopeKey("TARGET", item.targetId(), null),
          new ExecutionOrchestrationRepository.MetricScopeKey("PROTOCOL_VARIANT", null, item.protocolVariantId()),
          new ExecutionOrchestrationRepository.MetricScopeKey("TARGET_PROTOCOL_VARIANT", item.targetId(), item.protocolVariantId()));
      for (var key : keys) scopes.computeIfAbsent(key, ignored -> new java.util.ArrayList<>()).add(item.consolidatedAnalysisId());
    }
    var published = executions.publishedScopes(execution.id(), execution.claimToken()).stream()
        .map(ExecutionOrchestrationRepository.PublishedScope::scope).collect(java.util.stream.Collectors.toSet());
    if (!scopes.keySet().containsAll(published)) {
      throw new IllegalArgumentException("Published scope differs from execution plan");
    }
    for (var entry : scopes.entrySet()) {
      if (published.contains(entry.getKey())) continue;
      var reference = analysis.createMetricSnapshot(
          new AnalysisClient.CreateMetricSnapshotCommand(entry.getValue()), requestId(execution.id(), "metrics"));
      if (reference.metricSnapshotId() == null || reference.consolidatedAnalysisIds() == null
          || reference.consolidatedAnalysisIds().size() != entry.getValue().size()
          || !new java.util.HashSet<>(reference.consolidatedAnalysisIds()).equals(new java.util.HashSet<>(entry.getValue()))) {
        throw new IllegalArgumentException("Metric snapshot sources differ from required execution scope");
      }
      executions.publishScope(execution.id(), execution.claimToken(), entry.getKey(), reference.metricSnapshotId());
      return; // one bounded remote operation per lease; restart resumes remaining scopes
    }
    executions.finish(execution.id(), execution.claimToken(), List.copyOf(scopes.keySet()));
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
