package dev.agentvisibility.analysis.application;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** Typed boundary from the Java application to the private Python analysis service. */
public interface AnalysisClient {
  AnalysisHealth readiness(String requestId);

  AnalysisContextReference createContext(CreateAnalysisContextCommand command, String requestId);

  AnalysisBatchSummary createBatch(CreateAnalysisBatchCommand command, String requestId);

  AnalysisBatchDetail getBatch(UUID batchId, String requestId);

  AnalysisBatchSummary retryBatch(
      UUID batchId, RetryAnalysisBatchCommand command, String requestId);

  MetricSnapshotReference createMetricSnapshot(CreateMetricSnapshotCommand command, String requestId);

  record CreateMetricSnapshotCommand(
      @JsonProperty("consolidated_analysis_ids") List<UUID> consolidatedAnalysisIds) {
    public CreateMetricSnapshotCommand {
      consolidatedAnalysisIds = List.copyOf(consolidatedAnalysisIds);
      if (consolidatedAnalysisIds.isEmpty()
          || new java.util.HashSet<>(consolidatedAnalysisIds).size() != consolidatedAnalysisIds.size()) {
        throw new IllegalArgumentException("Metric scope must be explicit, nonempty and distinct");
      }
    }
  }

  record MetricSnapshotReference(
      @JsonProperty("metric_snapshot_id") UUID metricSnapshotId,
      @JsonProperty("scope_sha256") String scopeSha256,
      @JsonProperty("schema_version") String schemaVersion,
      String calculator,
      @JsonProperty("calculator_version") String calculatorVersion,
      @JsonProperty("consolidated_analysis_ids") List<UUID> consolidatedAnalysisIds) {}

  AnalysisReadModels.MetricSnapshotDetailResponse snapshot(UUID snapshotId, String requestId);
  AnalysisReadModels.SnapshotRunHistoryResponse runs(UUID snapshotId, int limit, String cursor, String requestId);
  AnalysisReadModels.SnapshotRunDetailResponse run(UUID snapshotId, UUID runId, String requestId);
  AnalysisReadModels.EntityListResponse entities(UUID snapshotId, String requestId);
  AnalysisReadModels.EntityDetailResponse entity(UUID snapshotId, UUID entityId, String requestId);
  AnalysisReadModels.EvidenceHistoryResponse evidence(UUID snapshotId, int limit, String cursor, String requestId);

  AnalysisReadModels.SourcesResponse sources(UUID snapshotId, String requestId);

  record AnalysisProfile(
      @JsonProperty("schema_version") String schemaVersion, List<String> analyzers) {}

  record AnalysisContextEntity(
      @JsonProperty("entity_id") UUID entityId,
      @JsonProperty("canonical_name") String canonicalName,
      List<String> aliases,
      List<String> domains) {}

  record CreateAnalysisContextCommand(
      @JsonProperty("schema_version") String schemaVersion,
      String language,
      List<AnalysisContextEntity> entities) {}

  record AnalysisContextReference(
      @JsonProperty("context_id") UUID contextId,
      @JsonProperty("schema_version") String schemaVersion,
      @JsonProperty("context_sha256") String contextSha256) {}

  record CreateAnalysisBatchCommand(
      @JsonProperty("external_execution_id") String externalExecutionId,
      @JsonProperty("analysis_context_id") UUID analysisContextId,
      @JsonProperty("analysis_context_sha256") String analysisContextSha256,
      @JsonProperty("run_ids") List<UUID> runIds,
      @JsonProperty("analysis_profile") AnalysisProfile analysisProfile,
      @JsonProperty("max_attempts") int maxAttempts) {}

  record RetryAnalysisBatchCommand(
      @JsonProperty("external_execution_id") String externalExecutionId) {}

  enum AnalysisJobState {
    PENDING,
    RUNNING,
    SUCCEEDED,
    RETRYABLE_FAILED,
    FAILED
  }

  record AnalysisHealth(String status) {}

  record AnalysisBatchSummary(
      @JsonProperty("analysis_batch_id") UUID analysisBatchId,
      @JsonProperty("external_execution_id") String externalExecutionId,
      AnalysisJobState status,
      @JsonProperty("total_items") int totalItems,
      @JsonProperty("succeeded_items") int succeededItems,
      @JsonProperty("failed_items") int failedItems,
      @JsonProperty("created_at") Instant createdAt,
      @JsonProperty("started_at") Instant startedAt,
      @JsonProperty("finished_at") Instant finishedAt) {}

  record AnalysisBatchItem(
      @JsonProperty("item_id") UUID itemId,
      @JsonProperty("run_id") UUID runId,
      AnalysisJobState status,
      @JsonProperty("attempt_count") int attemptCount,
      @JsonProperty("max_attempts") int maxAttempts,
      @JsonProperty("available_at") Instant availableAt,
      @JsonProperty("last_error_code") String lastErrorCode,
      @JsonProperty("last_error_summary") String lastErrorSummary,
      @JsonProperty("consolidated_analysis_id") UUID consolidatedAnalysisId,
      @JsonProperty("started_at") Instant startedAt,
      @JsonProperty("finished_at") Instant finishedAt,
      @JsonProperty("updated_at") Instant updatedAt) {}

  record AnalysisBatchDetail(
      @JsonProperty("analysis_batch_id") UUID analysisBatchId,
      @JsonProperty("external_execution_id") String externalExecutionId,
      AnalysisJobState status,
      @JsonProperty("total_items") int totalItems,
      @JsonProperty("succeeded_items") int succeededItems,
      @JsonProperty("failed_items") int failedItems,
      @JsonProperty("created_at") Instant createdAt,
      @JsonProperty("started_at") Instant startedAt,
      @JsonProperty("finished_at") Instant finishedAt,
      @JsonProperty("analysis_context_id") UUID analysisContextId,
      @JsonProperty("analysis_context_sha256") String analysisContextSha256,
      @JsonProperty("analysis_profile") AnalysisProfile analysisProfile,
      @JsonProperty("resolved_profile_sha256") String resolvedProfileSha256,
      List<AnalysisBatchItem> items) {}
}
