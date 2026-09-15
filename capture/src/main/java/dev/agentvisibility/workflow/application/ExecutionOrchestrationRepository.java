package dev.agentvisibility.workflow.application;

import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchDetail;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchSummary;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisContextReference;
import dev.agentvisibility.probe.application.ProbeRepository.Submission;
import dev.agentvisibility.workflow.domain.ExecutionState;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ExecutionOrchestrationRepository {
  record ExecutionWork(
      UUID id,
      ExecutionState status,
      String configurationJson,
      int logicalSamples,
      UUID analysisContextId,
      String analysisContextSha256,
      UUID analysisBatchId,
      int orchestrationAttempts, UUID claimToken) {}

  record CaptureWorkItem(
      UUID id,
      UUID executionId,
      UUID queryRevisionId,
      String targetSnapshotJson,
      String protocolVariantSnapshotJson) {}

  record CaptureProgress(
      int queued,
      int running,
      int succeeded,
      int failed,
      int terminalWithoutRun,
      List<UUID> selectedRunIds) {
    public CaptureProgress {
      selectedRunIds = List.copyOf(selectedRunIds);
    }

    public boolean readyForAnalysis(int logicalSamples) {
      return terminalWithoutRun == 0 && selectedRunIds.size() == logicalSamples;
    }
  }

  record FinalizationItem(UUID id, UUID targetId, UUID protocolVariantId,
      String status, UUID consolidatedAnalysisId) {}

  record MetricScopeKey(String scopeType, UUID targetId, UUID protocolVariantId) {}

  record PublishedScope(MetricScopeKey scope, UUID metricSnapshotId) {}

  List<FinalizationItem> finalizationItems(UUID executionId, UUID claimToken);

  List<PublishedScope> publishedScopes(UUID executionId, UUID claimToken);

  void publishScope(UUID executionId, UUID claimToken, MetricScopeKey scope, UUID metricSnapshotId);

  void finish(UUID executionId, UUID claimToken, List<MetricScopeKey> requiredScopes);

  void failAnalysis(UUID executionId, UUID claimToken, boolean partial);

  Optional<ExecutionWork> nextReady(Duration leaseDuration);

  Optional<CaptureWorkItem> nextPlannedItem(UUID executionId, UUID claimToken);

  void startCapturing(UUID executionId, UUID claimToken, AnalysisContextReference context);

  void attachCapture(UUID executionId, UUID claimToken, UUID itemId, Submission submission);

  CaptureProgress refreshCapture(UUID executionId, UUID claimToken);

  void bindAnalysisBatch(UUID executionId, UUID claimToken, AnalysisBatchSummary batch);

  void applyAnalysisBatch(UUID executionId, UUID claimToken, AnalysisBatchDetail batch);

  void defer(UUID executionId, UUID claimToken, String errorCode, Duration delay);

  void release(UUID executionId, UUID claimToken);

  void fail(UUID executionId, UUID claimToken, String errorCode);
}
