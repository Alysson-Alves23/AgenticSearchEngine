package dev.agentvisibility.workflow.application;

import dev.agentvisibility.workflow.domain.ApplicationExecution;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ApplicationExecutionRepository {
  record NewExecution(
      UUID id,
      UUID organizationId,
      UUID workspaceId,
      UUID createdByUserId,
      String idempotencyKey,
      String requestSha256,
      String configurationJson,
      String canonicalConfiguration,
      String configurationSha256,
      int repetitions,
      int logicalSamples,
      String localeJson,
      String analysisProfileJson,
      Instant createdAt,
      List<NewExecutionItem> items) {
    public NewExecution {
      items = List.copyOf(items);
    }
  }

  record NewExecutionItem(
      UUID id,
      UUID workspaceQueryId,
      UUID queryRevisionId,
      UUID targetId,
      UUID protocolVariantId,
      int replicationIndex,
      String targetSnapshotJson,
      String protocolVariantSnapshotJson) {}

  record CaptureCounts(int queued, int running, int succeeded, int failed) {}
  record AnalysisCounts(int pending, int running, int succeeded, int failed) {}
  record ExecutionDetail(UUID id, UUID workspaceId, dev.agentvisibility.workflow.domain.ExecutionState status,
      int logicalSamples, int repetitions, CaptureCounts capture, AnalysisCounts analysis,
      Instant createdAt, Instant queuedAt, Instant startedAt, Instant finishedAt, String errorCode) {}

  Optional<ExecutionDetail> detail(UUID workspaceId, UUID executionId);

  List<ExecutionDetail> list(UUID workspaceId, int limit, int offset);

  void lockIdempotencyKey(UUID workspaceId, String idempotencyKey);

  Optional<ApplicationExecution> existing(UUID workspaceId, String idempotencyKey);

  ApplicationExecution create(NewExecution execution);
}
