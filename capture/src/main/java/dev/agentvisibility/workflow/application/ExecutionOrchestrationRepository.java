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
      int orchestrationAttempts) {}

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

  Optional<ExecutionWork> nextReady();

  Optional<CaptureWorkItem> nextPlannedItem(UUID executionId);

  void startCapturing(UUID executionId, AnalysisContextReference context);

  void attachCapture(UUID executionId, UUID itemId, Submission submission);

  CaptureProgress refreshCapture(UUID executionId);

  void bindAnalysisBatch(UUID executionId, AnalysisBatchSummary batch);

  void applyAnalysisBatch(UUID executionId, AnalysisBatchDetail batch);

  void defer(UUID executionId, String errorCode, Duration delay);

  void fail(UUID executionId, String errorCode);
}
