package dev.agentvisibility.workflow.application;

import dev.agentvisibility.analysis.application.AnalysisClient;
import dev.agentvisibility.analysis.application.AnalysisClientException;
import dev.agentvisibility.analysis.application.AnalysisReadModels.*;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.workflow.domain.ExecutionState;
import java.util.List;
import java.util.Objects;
import java.util.UUID;
import java.util.function.Supplier;
import org.springframework.stereotype.Service;

@Service
public class ExecutionResultService {
  private final ApplicationExecutionService executions;
  private final ExecutionResultRepository results;
  private final AnalysisClient analysis;
  public ExecutionResultService(ApplicationExecutionService executions, ExecutionResultRepository results, AnalysisClient analysis) {
    this.executions = executions; this.results = results; this.analysis = analysis;
  }

  public record RunResult(ExecutionResultRepository.Sample sample, SnapshotRunDetailResponse analysis) {}
  public record Comparison(ExecutionResultRepository.Scope scope, MetricSnapshotDetailResponse metrics) {}

  public List<ExecutionResultRepository.Scope> scopes(UUID userId, UUID workspaceId, UUID executionId) {
    var execution = executions.detail(userId, workspaceId, executionId);
    if (execution.status() != ExecutionState.COMPLETED) throw new ApiException(409, "executionId", "Execution results are not published");
    return results.scopes(workspaceId, executionId);
  }

  private UUID snapshot(UUID userId, UUID workspaceId, UUID executionId, UUID targetId, UUID protocolId) {
    String type = targetId == null ? (protocolId == null ? "OVERALL" : "PROTOCOL_VARIANT")
        : (protocolId == null ? "TARGET" : "TARGET_PROTOCOL_VARIANT");
    return scopes(userId, workspaceId, executionId).stream()
        .filter(s -> s.scopeType().equals(type) && Objects.equals(s.targetId(), targetId) && Objects.equals(s.protocolVariantId(), protocolId))
        .map(ExecutionResultRepository.Scope::metricSnapshotId).findFirst().orElseThrow(() -> ApiException.missing("scope"));
  }

  public MetricSnapshotDetailResponse overview(UUID u, UUID w, UUID e, UUID target, UUID protocol, String requestId) {
    UUID snapshotId = snapshot(u,w,e,target,protocol);
    var result = call(() -> analysis.snapshot(snapshotId, requestId));
    requireIdentity(snapshotId, result.id());
    return result;
  }
  public SnapshotRunHistoryResponse runs(UUID u, UUID w, UUID e, UUID target, UUID protocol, int limit, String cursor, String requestId) {
    validatePage(limit, cursor);
    UUID snapshotId = snapshot(u,w,e,target,protocol);
    return call(() -> analysis.runs(snapshotId, limit, cursor, requestId));
  }
  public RunResult run(UUID u, UUID w, UUID e, UUID runId, String requestId) {
    UUID snapshotId = snapshot(u,w,e,null,null);
    var sample = results.sample(w,e,runId).orElseThrow(() -> ApiException.missing("runId"));
    var detail = call(() -> analysis.run(snapshotId, runId, requestId));
    if (!snapshotId.equals(detail.snapshot_id()) || !runId.equals(detail.run_id())
        || !sample.consolidatedAnalysisId().equals(detail.consolidated_analysis_id())) {
      throw new ApiException(502, "analysis", "Analysis result identity mismatch");
    }
    return new RunResult(sample, detail);
  }
  public EntityListResponse brands(UUID u, UUID w, UUID e, UUID target, UUID protocol, String requestId) {
    UUID snapshotId = snapshot(u,w,e,target,protocol);
    var result = call(() -> analysis.entities(snapshotId, requestId));
    requireIdentity(snapshotId, result.snapshot_id());
    return result;
  }
  public EntityDetailResponse brand(UUID u, UUID w, UUID e, UUID entityId, String requestId) {
    UUID snapshotId = snapshot(u,w,e,null,null);
    var result = call(() -> analysis.entity(snapshotId, entityId, requestId));
    requireIdentity(snapshotId, result.snapshot_id());
    requireIdentity(entityId, result.entity().entity_id());
    return result;
  }
  public EvidenceHistoryResponse evidence(UUID u, UUID w, UUID e, UUID target, UUID protocol, int limit, String cursor, String requestId) {
    validatePage(limit, cursor);
    UUID snapshotId = snapshot(u,w,e,target,protocol);
    var result = call(() -> analysis.evidence(snapshotId, limit, cursor, requestId));
    requireIdentity(snapshotId, result.snapshot_id());
    return result;
  }
  public List<Comparison> comparisons(UUID u, UUID w, UUID e, String requestId) {
    return scopes(u,w,e).stream().map(s -> new Comparison(s, call(() -> analysis.snapshot(s.metricSnapshotId(), requestId)))).toList();
  }
  public SourcesResponse sources(UUID u, UUID w, UUID e, UUID target, UUID protocol, String requestId) {
    UUID snapshotId = snapshot(u,w,e,target,protocol);
    var result = call(() -> analysis.sources(snapshotId, requestId));
    requireIdentity(snapshotId, result.snapshot_id());
    return result;
  }
  private static void requireIdentity(UUID expected, UUID actual) {
    if (!expected.equals(actual)) throw new ApiException(502, "analysis", "Analysis result identity mismatch");
  }
  private static void validatePage(int limit, String cursor) {
    if (limit < 1 || limit > 100 || (cursor != null && cursor.length() > 4096)) throw ApiException.invalid("pagination", "Invalid page request");
  }
  private static <T> T call(Supplier<T> operation) {
    try { return operation.get(); }
    catch (AnalysisClientException error) {
      int code = error.status() != null && (error.status() == 400 || error.status() == 404 || error.status() == 422) ? error.status() : 503;
      throw new ApiException(code, "analysis", code == 503 ? "Analysis service unavailable" : "Analysis resource or request is invalid");
    }
  }
}
