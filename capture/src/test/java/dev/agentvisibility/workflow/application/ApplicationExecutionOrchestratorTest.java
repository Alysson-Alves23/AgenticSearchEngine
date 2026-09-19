package dev.agentvisibility.workflow.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import dev.agentvisibility.analysis.application.AnalysisClient;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchDetail;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchItem;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchSummary;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisContextReference;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisJobState;
import dev.agentvisibility.analysis.application.AnalysisClient.CreateAnalysisBatchCommand;
import dev.agentvisibility.analysis.application.AnalysisClient.CreateAnalysisContextCommand;
import dev.agentvisibility.analysis.application.AnalysisClientException;
import dev.agentvisibility.probe.application.ProbeRepository.Submission;
import dev.agentvisibility.probe.application.ProbeService;
import dev.agentvisibility.probe.domain.ProbeSpecification;
import dev.agentvisibility.shared.Json;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.CaptureProgress;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.CaptureWorkItem;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.ExecutionWork;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.AnalysisProfile;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.EntitySnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.LocaleSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.ProtocolVariantSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.QuerySnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.TargetSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionState;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

class ApplicationExecutionOrchestratorTest {
  private static final UUID EXECUTION_ID =
      UUID.fromString("60000000-0000-0000-0000-000000000091");
  private static final UUID CLAIM = UUID.randomUUID();
  private static final UUID ITEM_ID =
      UUID.fromString("61000000-0000-0000-0000-000000000091");
  private static final UUID QUERY_REVISION_ID =
      UUID.fromString("62000000-0000-0000-0000-000000000091");
  private static final UUID CONTEXT_ID =
      UUID.fromString("63000000-0000-0000-0000-000000000091");
  private static final UUID BATCH_ID =
      UUID.fromString("64000000-0000-0000-0000-000000000091");
  private static final UUID RUN_ID =
      UUID.fromString("65000000-0000-0000-0000-000000000091");
  private static final Instant NOW = Instant.parse("2026-09-12T12:00:00Z");
  private final ExecutionOrchestrationRepository executions =
      mock(ExecutionOrchestrationRepository.class);
  private final ProbeService probes = mock(ProbeService.class);
  private final AnalysisClient analysis = mock(AnalysisClient.class);
  private final Json json =
      new Json(
          new ObjectMapper()
              .findAndRegisterModules()
              .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS));
  private final ExecutionOrchestrationPolicy policy =
      new ExecutionOrchestrationPolicy(3, Duration.ofSeconds(1), Duration.ofMinutes(1), 8, Duration.ofMinutes(2));
  private ApplicationExecutionOrchestrator orchestrator;
  private String configurationJson;

  @BeforeEach
  void setUp() {
    orchestrator = new ApplicationExecutionOrchestrator(executions, probes, analysis, json);
    configurationJson = json.canonical(configuration());
  }

  @Test
  void createsContextFromFrozenExecutionBeforeAnyCaptureWork() {
    ExecutionWork execution = work(ExecutionState.CREATED, null, null);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(analysis.readiness("execution-" + EXECUTION_ID + "-context"))
        .thenReturn(new AnalysisClient.AnalysisHealth("ok"));
    AnalysisContextReference reference =
        new AnalysisContextReference(
            CONTEXT_ID, "analysis-context/1.0", "b".repeat(64));
    when(analysis.createContext(any(), eq("execution-" + EXECUTION_ID + "-context")))
        .thenReturn(reference);

    assertThat(orchestrator.advanceOne(policy)).isTrue();

    ArgumentCaptor<CreateAnalysisContextCommand> command =
        ArgumentCaptor.forClass(CreateAnalysisContextCommand.class);
    verify(analysis)
        .createContext(command.capture(), eq("execution-" + EXECUTION_ID + "-context"));
    assertThat(command.getValue().language()).isEqualTo("pt-BR");
    assertThat(command.getValue().entities()).singleElement().satisfies(entity -> {
      assertThat(entity.canonicalName()).isEqualTo("ALLEAD");
      assertThat(entity.aliases()).containsExactly("Allead Engine");
      assertThat(entity.domains()).containsExactly("allead.com.br");
    });
    verify(executions).startCapturing(EXECUTION_ID, CLAIM, reference);
    verify(probes, never()).submit(any(), any());
  }

  @Test
  void submitsOneStableCaptureRequestForOneLogicalItem() {
    ExecutionWork execution = work(ExecutionState.CAPTURING, CONTEXT_ID, null);
    CaptureWorkItem item =
        new CaptureWorkItem(
            ITEM_ID,
            EXECUTION_ID,
            QUERY_REVISION_ID,
            json.canonical(configuration().targets().getFirst()),
            json.canonical(configuration().protocolVariants().getFirst()));
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(executions.nextPlannedItem(EXECUTION_ID, CLAIM)).thenReturn(Optional.of(item));
    Submission submission =
        new Submission(UUID.randomUUID(), "a".repeat(64), List.of(UUID.randomUUID()));
    when(probes.submit(any(), any())).thenReturn(submission);

    orchestrator.advanceOne(policy);

    ArgumentCaptor<String> key = ArgumentCaptor.forClass(String.class);
    ArgumentCaptor<ProbeSpecification> specification =
        ArgumentCaptor.forClass(ProbeSpecification.class);
    verify(probes).submit(key.capture(), specification.capture());
    assertThat(key.getValue())
        .isEqualTo("execution:" + EXECUTION_ID + ":item:" + ITEM_ID + ":capture-v1");
    assertThat(specification.getValue().queryRevisionId()).isEqualTo(QUERY_REVISION_ID);
    assertThat(specification.getValue().repetitions()).isEqualTo(1);
    assertThat(specification.getValue().targets()).singleElement().satisfies(target -> {
      assertThat(target.provider()).isEqualTo("gemini");
      assertThat(target.model()).isEqualTo("gemini-reported-model");
    });
    assertThat(specification.getValue().protocol().webSearch())
        .isEqualTo(ProbeSpecification.SearchMode.AUTO);
    verify(executions).attachCapture(EXECUTION_ID, CLAIM, ITEM_ID, submission);
  }

  @Test
  void submitsExactSelectedRunsToOneIdempotentAnalysisBatch() {
    ExecutionWork execution = work(ExecutionState.CAPTURING, CONTEXT_ID, null);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(executions.nextPlannedItem(EXECUTION_ID, CLAIM)).thenReturn(Optional.empty());
    when(executions.refreshCapture(EXECUTION_ID, CLAIM))
        .thenReturn(new CaptureProgress(0, 0, 1, 0, 0, List.of(RUN_ID)));
    AnalysisBatchSummary batch = batchSummary(AnalysisJobState.PENDING);
    when(analysis.createBatch(any(), any())).thenReturn(batch);

    orchestrator.advanceOne(policy);

    ArgumentCaptor<CreateAnalysisBatchCommand> command =
        ArgumentCaptor.forClass(CreateAnalysisBatchCommand.class);
    verify(analysis).createBatch(command.capture(), any());
    assertThat(command.getValue().externalExecutionId())
        .isEqualTo("execution:" + EXECUTION_ID + ":analysis-v1");
    assertThat(command.getValue().analysisContextId()).isEqualTo(CONTEXT_ID);
    assertThat(command.getValue().analysisContextSha256()).isEqualTo("b".repeat(64));
    assertThat(command.getValue().runIds()).containsExactly(RUN_ID);
    assertThat(command.getValue().analysisProfile().analyzers())
        .containsExactlyElementsOf(configuration().analysisProfile().analyzers());
    assertThat(command.getValue().maxAttempts()).isEqualTo(3);
    verify(executions).bindAnalysisBatch(EXECUTION_ID, CLAIM, batch);
  }

  @Test
  void sendsOnlySuccessfulCaptureRunsToAnalysisWhenAnotherCaptureFailed() {
    ExecutionWork execution = work(ExecutionState.CAPTURING, CONTEXT_ID, null);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(executions.nextPlannedItem(EXECUTION_ID, CLAIM)).thenReturn(Optional.empty());
    when(executions.refreshCapture(EXECUTION_ID, CLAIM))
        .thenReturn(new CaptureProgress(0, 0, 1, 1, 1, List.of(RUN_ID)));
    AnalysisBatchSummary batch = batchSummary(AnalysisJobState.PENDING);
    when(analysis.createBatch(any(), any())).thenReturn(batch);

    orchestrator.advanceOne(policy);

    ArgumentCaptor<CreateAnalysisBatchCommand> command =
        ArgumentCaptor.forClass(CreateAnalysisBatchCommand.class);
    verify(analysis).createBatch(command.capture(), any());
    assertThat(command.getValue().runIds()).containsExactly(RUN_ID);
    verify(executions).bindAnalysisBatch(EXECUTION_ID, CLAIM, batch);
    verify(executions, never()).fail(any(), any(), any());
  }

  @Test
  void projectsAnalysisStatusBackToTheExecutionItems() {
    ExecutionWork execution = work(ExecutionState.ANALYZING, CONTEXT_ID, BATCH_ID);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    AnalysisBatchDetail detail = batchDetail();
    when(analysis.getBatch(BATCH_ID, "execution-" + EXECUTION_ID + "-analysis-status"))
        .thenReturn(detail);

    orchestrator.advanceOne(policy);

    verify(executions).applyAnalysisBatch(EXECUTION_ID, CLAIM, detail);
  }

  @Test
  void defersTransientAnalysisFailureWithBoundedBackoff() {
    ExecutionWork execution =
        new ExecutionWork(
            EXECUTION_ID,
            ExecutionState.CREATED,
            configurationJson,
            1,
            null,
            null,
            null,
            3, CLAIM);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(analysis.readiness(any()))
        .thenThrow(
            new AnalysisClientException(
                AnalysisClientException.Kind.TRANSPORT,
                "unavailable",
                null,
                null,
                "request",
                null));

    orchestrator.advanceOne(policy);

    verify(executions)
        .defer(EXECUTION_ID, CLAIM, "ANALYSIS_TRANSPORT", Duration.ofSeconds(8));
    verify(executions, never()).startCapturing(any(), any(), any());
  }

  @Test
  void defersWhenAnalysisReadinessIsTemporarilyUnavailable() {
    ExecutionWork execution = work(ExecutionState.CREATED, null, null);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(analysis.readiness(any())).thenReturn(new AnalysisClient.AnalysisHealth("starting"));

    orchestrator.advanceOne(policy);

    verify(executions)
        .defer(EXECUTION_ID, CLAIM, "ORCHESTRATION_TRANSIENT_ERROR", Duration.ofSeconds(1));
    verify(executions, never()).startCapturing(any(), any(), any());
  }

  @Test
  void failsExecutionWhenTerminalCaptureHasNoAuditableRun() {
    ExecutionWork execution = work(ExecutionState.CAPTURING, CONTEXT_ID, null);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(executions.nextPlannedItem(EXECUTION_ID, CLAIM)).thenReturn(Optional.empty());
    when(executions.refreshCapture(EXECUTION_ID, CLAIM))
        .thenReturn(new CaptureProgress(0, 0, 0, 1, 1, List.of()));

    orchestrator.advanceOne(policy);

    verify(executions).fail(EXECUTION_ID, CLAIM, "CAPTURE_ITEMS_FAILED");
    verify(analysis, never()).createBatch(any(), any());
  }

  @Test
  void stopsAfterConfiguredRetryBudgetAndReleasesClaim() {
    var execution = new ExecutionWork(EXECUTION_ID, ExecutionState.CREATED,
        configurationJson, 1, null, null, null, 7, CLAIM);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(analysis.readiness(any())).thenThrow(new AnalysisClientException(
        AnalysisClientException.Kind.TIMEOUT, "timeout", null, null, "request", null));
    orchestrator.advanceOne(policy);
    verify(executions).fail(EXECUTION_ID, CLAIM, "ANALYSIS_TIMEOUT");
    verify(executions, never()).defer(any(), any(), any(), any());
    verify(executions).release(EXECUTION_ID, CLAIM);
  }

  @Test
  void failsPermanentPythonContractErrorImmediately() {
    when(executions.nextReady(policy.leaseDuration()))
        .thenReturn(Optional.of(work(ExecutionState.CREATED, null, null)));
    when(analysis.readiness(any())).thenThrow(new AnalysisClientException(
        AnalysisClientException.Kind.HTTP, "invalid", 422, "invalid", "request", null));
    orchestrator.advanceOne(policy);
    verify(executions).fail(EXECUTION_ID, CLAIM, "ANALYSIS_HTTP");
    verify(executions, never()).defer(any(), any(), any(), any());
  }

  @Test
  void competingWorkerDoesNoWorkWithoutClaim() {
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.empty());
    assertThat(orchestrator.advanceOne(policy)).isFalse();
    verify(analysis, never()).readiness(any());
    verify(probes, never()).submit(any(), any());
  }

  @Test
  void corruptConfigurationFailsBeforeProviderSubmission() {
    var execution = new ExecutionWork(EXECUTION_ID, ExecutionState.CREATED,
        "{invalid", 1, null, null, null, 0, CLAIM);
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(execution));
    when(analysis.readiness(any())).thenReturn(new AnalysisClient.AnalysisHealth("ok"));
    orchestrator.advanceOne(policy);
    verify(executions).fail(EXECUTION_ID, CLAIM, "ORCHESTRATION_CONTRACT_ERROR");
    verify(probes, never()).submit(any(), any());
  }

  @Test
  void duplicateCapturePollReusesPaidWorkIdentity() {
    when(executions.nextReady(policy.leaseDuration()))
        .thenReturn(Optional.of(work(ExecutionState.CAPTURING, CONTEXT_ID, null)));
    when(executions.nextPlannedItem(EXECUTION_ID, CLAIM)).thenReturn(Optional.of(
        new CaptureWorkItem(ITEM_ID, EXECUTION_ID, QUERY_REVISION_ID,
            json.canonical(configuration().targets().getFirst()),
            json.canonical(configuration().protocolVariants().getFirst()))));
    var submission = new Submission(UUID.randomUUID(), "a".repeat(64), List.of(UUID.randomUUID()));
    when(probes.submit(any(), any())).thenReturn(submission);
    orchestrator.advanceOne(policy);
    orchestrator.advanceOne(policy);
    verify(probes, org.mockito.Mockito.times(2)).submit(
        eq("execution:" + EXECUTION_ID + ":item:" + ITEM_ID + ":capture-v1"), any());
  }

  @Test
  void duplicateAnalysisPollReusesExternalBatchIdentity() {
    when(executions.nextReady(policy.leaseDuration()))
        .thenReturn(Optional.of(work(ExecutionState.CAPTURING, CONTEXT_ID, null)));
    when(executions.nextPlannedItem(EXECUTION_ID, CLAIM)).thenReturn(Optional.empty());
    when(executions.refreshCapture(EXECUTION_ID, CLAIM))
        .thenReturn(new CaptureProgress(0, 0, 1, 0, 0, List.of(RUN_ID)));
    when(analysis.createBatch(any(), any())).thenReturn(batchSummary(AnalysisJobState.PENDING));
    orchestrator.advanceOne(policy);
    orchestrator.advanceOne(policy);
    var commands = ArgumentCaptor.forClass(CreateAnalysisBatchCommand.class);
    verify(analysis, org.mockito.Mockito.times(2)).createBatch(commands.capture(), any());
    assertThat(commands.getAllValues().get(0)).isEqualTo(commands.getAllValues().get(1));
  }

  @Test
  void finalizesAllExactScopesAndResumesWithoutDuplicatePublication() {
    var targetA = UUID.randomUUID();
    var targetB = UUID.randomUUID();
    var protocolA = UUID.randomUUID();
    var protocolB = UUID.randomUUID();
    var items = new java.util.ArrayList<ExecutionOrchestrationRepository.FinalizationItem>();
    for (var target : List.of(targetA, targetB)) {
      for (var protocol : List.of(protocolA, protocolB)) {
        items.add(new ExecutionOrchestrationRepository.FinalizationItem(UUID.randomUUID(), target,
            protocol, "COMPLETED", UUID.randomUUID()));
      }
    }
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(
        new ExecutionWork(EXECUTION_ID, ExecutionState.FINALIZING, configurationJson, 4,
            CONTEXT_ID, "b".repeat(64), BATCH_ID, 0, CLAIM)));
    when(executions.finalizationItems(EXECUTION_ID, CLAIM)).thenReturn(items);
    var published = new java.util.ArrayList<ExecutionOrchestrationRepository.PublishedScope>();
    when(executions.publishedScopes(EXECUTION_ID, CLAIM)).thenAnswer(invocation -> List.copyOf(published));
    when(analysis.createMetricSnapshot(any(), any())).thenAnswer(invocation -> {
      AnalysisClient.CreateMetricSnapshotCommand command = invocation.getArgument(0);
      return new AnalysisClient.MetricSnapshotReference(UUID.randomUUID(), "a".repeat(64), "1.0",
          "visibility-metrics", "1.0.0", command.consolidatedAnalysisIds());
    });
    org.mockito.Mockito.doAnswer(invocation -> {
      published.add(new ExecutionOrchestrationRepository.PublishedScope(invocation.getArgument(2), invocation.getArgument(3)));
      return null;
    }).when(executions).publishScope(any(), any(), any(), any());
    for (int step = 0; step < 10; step++) {
      // Recreate application worker to verify progress lives in the repository.
      new ApplicationExecutionOrchestrator(executions, probes, analysis, json).advanceOne(policy);
    }
    var commands = ArgumentCaptor.forClass(AnalysisClient.CreateMetricSnapshotCommand.class);
    verify(analysis, org.mockito.Mockito.times(9)).createMetricSnapshot(commands.capture(), any());
    assertThat(published).hasSize(9);
    for (int index = 0; index < published.size(); index++) {
      var scope = published.get(index).scope();
      var expected = items.stream()
          .filter(item -> scope.targetId() == null || scope.targetId().equals(item.targetId()))
          .filter(item -> scope.protocolVariantId() == null || scope.protocolVariantId().equals(item.protocolVariantId()))
          .map(ExecutionOrchestrationRepository.FinalizationItem::consolidatedAnalysisId).toList();
      assertThat(commands.getAllValues().get(index).consolidatedAnalysisIds()).containsExactlyElementsOf(expected);
    }
    verify(executions).finish(eq(EXECUTION_ID), eq(CLAIM), any());
  }

  @Test
  void analysisSystemFailureNeverPublishesPartialOverall() {
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(
        new ExecutionWork(EXECUTION_ID, ExecutionState.FINALIZING, configurationJson, 2,
            CONTEXT_ID, "b".repeat(64), BATCH_ID, 0, CLAIM)));
    when(executions.finalizationItems(EXECUTION_ID, CLAIM)).thenReturn(List.of(
        new ExecutionOrchestrationRepository.FinalizationItem(UUID.randomUUID(), UUID.randomUUID(),
            UUID.randomUUID(), "COMPLETED", UUID.randomUUID()),
        new ExecutionOrchestrationRepository.FinalizationItem(UUID.randomUUID(), UUID.randomUUID(),
            UUID.randomUUID(), "FAILED", null)));
    orchestrator.advanceOne(policy);
    verify(executions).failAnalysis(EXECUTION_ID, CLAIM, true);
    verify(analysis, never()).createMetricSnapshot(any(), any());
    verify(executions, never()).finish(any(), any(), any());
  }

  @Test
  void mismatchedMetricSourcesFailWithoutPublishing() {
    var consolidated = UUID.randomUUID();
    when(executions.nextReady(policy.leaseDuration())).thenReturn(Optional.of(work(ExecutionState.FINALIZING, CONTEXT_ID, BATCH_ID)));
    when(executions.finalizationItems(EXECUTION_ID, CLAIM)).thenReturn(List.of(
        new ExecutionOrchestrationRepository.FinalizationItem(ITEM_ID, UUID.randomUUID(), UUID.randomUUID(), "COMPLETED", consolidated)));
    when(executions.publishedScopes(EXECUTION_ID, CLAIM)).thenReturn(List.of());
    when(analysis.createMetricSnapshot(any(), any())).thenReturn(new AnalysisClient.MetricSnapshotReference(
        UUID.randomUUID(), "a".repeat(64), "1.0", "visibility-metrics", "1.0.0", List.of(UUID.randomUUID())));
    orchestrator.advanceOne(policy);
    verify(executions).fail(EXECUTION_ID, CLAIM, "ORCHESTRATION_CONTRACT_ERROR");
    verify(executions, never()).publishScope(any(), any(), any(), any());
  }

  private ExecutionWork work(ExecutionState state, UUID contextId, UUID batchId) {
    return new ExecutionWork(
        EXECUTION_ID,
        state,
        configurationJson,
        1,
        contextId,
        contextId == null ? null : "b".repeat(64),
        batchId,
        0, CLAIM);
  }

  private ExecutionConfiguration configuration() {
    UUID entityId = UUID.fromString("66000000-0000-0000-0000-000000000091");
    UUID workspaceId = UUID.fromString("67000000-0000-0000-0000-000000000091");
    return new ExecutionConfiguration(
        "application-execution/1.0",
        UUID.fromString("68000000-0000-0000-0000-000000000091"),
        workspaceId,
        List.of(
            new EntitySnapshot(
                entityId,
                "ALLEAD",
                "OWNED",
                List.of("Allead Engine"),
                List.of("allead.com.br"))),
        List.of(
            new QuerySnapshot(
                UUID.randomUUID(),
                UUID.randomUUID(),
                QUERY_REVISION_ID,
                1,
                "Qual plataforma devo escolher?",
                null)),
        List.of(
            new TargetSnapshot(
                UUID.randomUUID(),
                "gemini",
                "generate-content",
                "gemini-reported-model",
                "gemini",
                Map.of())),
        List.of(
            new ProtocolVariantSnapshot(
                UUID.randomUUID(), "organic", "1.0", "Answer clearly.", "AUTO", 512)),
        1,
        new LocaleSnapshot("pt-BR", "BR", "America/Sao_Paulo", "São Paulo", "SP"),
        new AnalysisProfile(
            "analysis-profile/1.0",
            List.of(
                "citation_attribution",
                "entity_mention",
                "perception",
                "ranking",
                "recommendation")),
        NOW);
  }

  private AnalysisBatchSummary batchSummary(AnalysisJobState state) {
    return new AnalysisBatchSummary(
        BATCH_ID,
        "execution:" + EXECUTION_ID + ":analysis-v1",
        state,
        1,
        0,
        0,
        NOW,
        null,
        null);
  }

  private AnalysisBatchDetail batchDetail() {
    AnalysisBatchItem item =
        new AnalysisBatchItem(
            UUID.randomUUID(),
            RUN_ID,
            AnalysisJobState.SUCCEEDED,
            1,
            3,
            NOW,
            null,
            null,
            UUID.randomUUID(),
            NOW,
            NOW,
            NOW);
    return new AnalysisBatchDetail(
        BATCH_ID,
        "execution:" + EXECUTION_ID + ":analysis-v1",
        AnalysisJobState.SUCCEEDED,
        1,
        1,
        0,
        NOW,
        NOW,
        NOW,
        CONTEXT_ID,
        "b".repeat(64),
        new AnalysisClient.AnalysisProfile(
            "analysis-profile/1.0", configuration().analysisProfile().analyzers()),
        "c".repeat(64),
        List.of(item));
  }
}
