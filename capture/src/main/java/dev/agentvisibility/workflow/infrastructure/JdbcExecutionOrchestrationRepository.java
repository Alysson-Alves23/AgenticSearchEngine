package dev.agentvisibility.workflow.infrastructure;

import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchDetail;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchItem;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchSummary;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisContextReference;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisJobState;
import dev.agentvisibility.probe.application.ProbeRepository.Submission;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository;
import dev.agentvisibility.workflow.domain.ExecutionState;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Duration;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

@Repository
public class JdbcExecutionOrchestrationRepository
    implements ExecutionOrchestrationRepository {
  private final JdbcTemplate jdbc;

  public JdbcExecutionOrchestrationRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  @Override
  public Optional<ExecutionWork> nextReady(Duration leaseDuration) {
    return jdbc.query(
            """
            WITH candidate AS (
              SELECT id FROM app.executions
              WHERE status IN ('CREATED', 'QUEUED', 'CAPTURING', 'ANALYZING', 'FINALIZING')
                AND orchestration_available_at <= clock_timestamp()
                AND (orchestration_claim_expires_at IS NULL
                     OR orchestration_claim_expires_at <= clock_timestamp())
              ORDER BY orchestration_available_at, updated_at, created_at, id
              FOR UPDATE SKIP LOCKED LIMIT 1
            )
            UPDATE app.executions e
            SET orchestration_claim_token = ?,
                orchestration_claim_expires_at = clock_timestamp() + (? * interval '1 millisecond')
            FROM candidate c WHERE e.id = c.id
            RETURNING e.*
            """,
            this::executionWork, UUID.randomUUID(), leaseDuration.toMillis())
        .stream()
        .findFirst();
  }

  @Override
  @Transactional
  public Optional<CaptureWorkItem> nextPlannedItem(UUID executionId, UUID claimToken) {
    requireClaim(executionId, claimToken);
    return jdbc.query(
            """
            SELECT id, execution_id, query_revision_id,
                   target_snapshot, protocol_variant_snapshot
            FROM app.execution_items
            WHERE execution_id = ?
              AND status = 'PLANNED'
              AND capture_job_id IS NULL
            ORDER BY created_at, id
            LIMIT 1
            """,
            this::captureWorkItem,
            executionId)
        .stream()
        .findFirst();
  }

  @Override
  @Transactional
  public void startCapturing(UUID executionId, UUID claimToken, AnalysisContextReference context) {
    requireClaim(executionId, claimToken);
    int changed =
        jdbc.update(
            """
            UPDATE app.executions
            SET status = 'CAPTURING',
                analysis_context_id = ?,
                analysis_context_sha256 = ?,
                queued_at = COALESCE(queued_at, clock_timestamp()),
                started_at = COALESCE(started_at, clock_timestamp()),
                orchestration_attempts = 0,
                orchestration_available_at = clock_timestamp(),
                last_orchestration_error_code = NULL,
                updated_at = clock_timestamp()
            WHERE id = ?
              AND status IN ('CREATED', 'QUEUED', 'CAPTURING')
              AND (
                analysis_context_id IS NULL
                OR (
                  analysis_context_id = ?
                  AND analysis_context_sha256 = ?
                )
              )
            """,
            context.contextId(),
            context.contextSha256(),
            executionId,
            context.contextId(),
            context.contextSha256());
    requireChanged(changed, "Execution context could not be bound");
  }

  @Override
  @Transactional
  public void attachCapture(UUID executionId, UUID claimToken, UUID itemId, Submission submission) {
    requireClaim(executionId, claimToken);
    if (submission.jobIds().size() != 1) {
      throw new IllegalArgumentException("One Capture job is required per execution item");
    }
    UUID jobId = submission.jobIds().getFirst();
    int changed =
        jdbc.update(
            """
            UPDATE app.execution_items
            SET status = 'QUEUED',
                capture_request_id = ?,
                capture_job_id = ?,
                started_at = COALESCE(started_at, clock_timestamp())
            WHERE id = ? AND execution_id = ?
              AND (
                capture_request_id IS NULL
                OR (capture_request_id = ? AND capture_job_id = ?)
              )
            """,
            submission.id(),
            jobId,
            itemId,
            executionId,
            submission.id(),
            jobId);
    requireChanged(changed, "Execution item Capture identity conflicts");
    touch(executionId);
  }

  @Override
  @Transactional
  public CaptureProgress refreshCapture(UUID executionId, UUID claimToken) {
    requireClaim(executionId, claimToken);
    jdbc.update(
        """
        UPDATE app.execution_items item
        SET status = CASE job.state
          WHEN 'RUNNING' THEN 'CAPTURING'
          ELSE 'QUEUED'
        END
        FROM public.probe_jobs job
        WHERE item.execution_id = ?
          AND item.capture_job_id = job.id
          AND item.selected_run_id IS NULL
          AND job.state IN ('PENDING', 'RETRY_WAIT', 'RUNNING')
        """,
        executionId);
    jdbc.update(
        """
        UPDATE app.execution_items item
        SET status = 'CAPTURED',
            capture_run_id = selected.id,
            selected_run_id = selected.id,
            finished_at = COALESCE(item.finished_at, clock_timestamp())
        FROM public.probe_jobs job
        JOIN LATERAL (
          SELECT run.id
          FROM public.probe_runs run
          WHERE run.job_id = job.id AND run.attempt_number = job.attempt_number
          ORDER BY run.attempt_number DESC, run.created_at DESC, run.id DESC
          LIMIT 1
        ) selected ON true
        WHERE item.execution_id = ?
          AND item.capture_job_id = job.id
          AND item.selected_run_id IS NULL
          AND job.state = 'COMPLETED'
        """,
        executionId);
    jdbc.update(
        """
        UPDATE app.execution_items item
        SET status = 'FAILED',
            capture_run_id = terminal.id,
            analysis_state = 'FAILED',
            failure = CASE
              WHEN terminal.id IS NULL THEN jsonb_build_object('code', 'CAPTURE_TERMINAL_WITHOUT_RUN')
              ELSE jsonb_build_object(
                'code', COALESCE(NULLIF(terminal.record ->> 'failure_code', ''), 'CAPTURE_FAILED'),
                'capture_run_id', terminal.id,
                'transport_outcome', terminal.outcome)
            END,
            finished_at = COALESCE(item.finished_at, clock_timestamp())
        FROM public.probe_jobs job
        LEFT JOIN LATERAL (
          SELECT run.id, run.record, run.outcome
          FROM public.probe_runs run
          WHERE run.job_id = job.id AND run.attempt_number = job.attempt_number
          ORDER BY run.attempt_number DESC, run.created_at DESC, run.id DESC
          LIMIT 1
        ) terminal ON true
        WHERE item.execution_id = ?
          AND item.capture_job_id = job.id
          AND item.selected_run_id IS NULL
          AND job.state IN ('COMPLETED', 'FAILED', 'CANCELLED')
        """,
        executionId);

    CaptureProgress progress = captureProgress(executionId);
    jdbc.update(
        """
        UPDATE app.executions
        SET capture_queued = ?, capture_running = ?,
            capture_succeeded = ?, capture_failed = ?,
            orchestration_available_at = clock_timestamp(),
            updated_at = clock_timestamp()
        WHERE id = ? AND status = 'CAPTURING'
        """,
        progress.queued(),
        progress.running(),
        progress.succeeded(),
        progress.failed(),
        executionId);
    return progress;
  }

  @Override
  @Transactional
  public void bindAnalysisBatch(UUID executionId, UUID claimToken, AnalysisBatchSummary batch) {
    requireClaim(executionId, claimToken);
    int changed =
        jdbc.update(
            """
        UPDATE app.executions
        SET status = 'ANALYZING', analysis_batch_id = ?,
                analysis_pending = ?,
                orchestration_attempts = 0,
                orchestration_available_at = clock_timestamp(),
                last_orchestration_error_code = NULL,
                updated_at = clock_timestamp()
            WHERE id = ? AND status IN ('CAPTURING', 'ANALYZING')
              AND (analysis_batch_id IS NULL OR analysis_batch_id = ?)
            """,
            batch.analysisBatchId(),
            batch.totalItems(),
            executionId,
            batch.analysisBatchId());
    requireChanged(changed, "Execution analysis batch conflicts");
    jdbc.update(
        """
        UPDATE app.execution_items
        SET status = 'ANALYZING', analysis_state = 'PENDING'
        WHERE execution_id = ? AND selected_run_id IS NOT NULL
          AND analysis_state = 'PENDING'
        """,
        executionId);
  }

  @Override
  @Transactional
  public void applyAnalysisBatch(UUID executionId, UUID claimToken, AnalysisBatchDetail batch) {
    requireClaim(executionId, claimToken);
    List<UUID> expected =
        jdbc.queryForList(
            """
            SELECT selected_run_id
            FROM app.execution_items
            WHERE execution_id = ? AND selected_run_id IS NOT NULL
            ORDER BY created_at, id
            """,
            UUID.class,
            executionId);
    List<AnalysisBatchItem> items = batch.items();
    if (items == null
        || expected.size() != items.size()
        || expected.size() != batch.totalItems()
        || !new HashSet<>(expected).equals(
            items.stream().map(AnalysisBatchItem::runId).collect(java.util.stream.Collectors.toSet()))) {
      throw new IllegalArgumentException("Analysis batch Runs differ from the execution snapshot");
    }
    for (AnalysisBatchItem item : items) {
      String analysisState = analysisState(item.status());
      String itemStatus = itemStatus(item.status());
      if (item.status() == AnalysisJobState.SUCCEEDED
          && item.consolidatedAnalysisId() == null) {
        throw new IllegalArgumentException("Succeeded analysis item has no consolidated result");
      }
      int changed =
          jdbc.update(
              """
              UPDATE app.execution_items
              SET status = ?, analysis_state = ?, consolidated_analysis_id = ?,
                  finished_at = CASE
                    WHEN ? IN ('COMPLETED', 'FAILED')
                    THEN COALESCE(finished_at, clock_timestamp())
                    ELSE finished_at
                  END
              WHERE execution_id = ? AND selected_run_id = ?
              """,
              itemStatus,
              analysisState,
              item.consolidatedAnalysisId(),
              itemStatus,
              executionId,
              item.runId());
      requireChanged(changed, "Analysis item does not belong to execution");
    }

    AnalysisCounts counts = analysisCounts(executionId);
    boolean terminal =
        batch.status() == AnalysisJobState.SUCCEEDED
            || batch.status() == AnalysisJobState.FAILED;
    jdbc.update(
        """
        UPDATE app.executions
        SET status = ?, analysis_pending = ?, analysis_running = ?,
            analysis_succeeded = ?, analysis_failed = ?,
            orchestration_attempts = 0,
            orchestration_available_at = clock_timestamp(),
            last_orchestration_error_code = NULL,
            updated_at = clock_timestamp()
        WHERE id = ? AND status = 'ANALYZING' AND analysis_batch_id = ?
        """,
        terminal ? "FINALIZING" : "ANALYZING",
        counts.pending(),
        counts.running(),
        counts.succeeded(),
        counts.failed(),
        executionId,
        batch.analysisBatchId());
  }

  @Override
  @Transactional
  public void defer(UUID executionId, UUID claimToken, String errorCode, Duration delay) {
    requireClaim(executionId, claimToken);
    jdbc.update(
        """
        UPDATE app.executions
        SET orchestration_attempts = orchestration_attempts + 1,
            orchestration_available_at = clock_timestamp() + (? * interval '1 millisecond'),
            last_orchestration_error_code = ?, updated_at = clock_timestamp()
        WHERE id = ?
          AND status IN ('CREATED', 'QUEUED', 'CAPTURING', 'ANALYZING', 'FINALIZING')
        """,
        delay.toMillis(),
        errorCode,
        executionId);
  }

  @Override
  @Transactional
  public void fail(UUID executionId, UUID claimToken, String errorCode) {
    requireClaim(executionId, claimToken);
    jdbc.update(
        """
        UPDATE app.executions
        SET status = 'FAILED', last_orchestration_error_code = ?,
            finished_at = COALESCE(finished_at, clock_timestamp()),
            updated_at = clock_timestamp()
        WHERE id = ?
          AND status IN ('CREATED', 'QUEUED', 'CAPTURING', 'ANALYZING', 'FINALIZING')
        """,
        errorCode,
        executionId);
  }

  @Override
  public void release(UUID executionId, UUID claimToken) {
    jdbc.update("""
        UPDATE app.executions SET orchestration_claim_token = NULL,
          orchestration_claim_expires_at = NULL
        WHERE id = ? AND orchestration_claim_token = ?
        """, executionId, claimToken);
  }

  private void requireClaim(UUID executionId, UUID claimToken) {
    var owned = jdbc.queryForList("""
        SELECT id FROM app.executions
        WHERE id = ? AND orchestration_claim_token = ?
          AND orchestration_claim_expires_at > clock_timestamp()
        FOR UPDATE
        """, UUID.class, executionId, claimToken);
    if (owned.isEmpty()) throw new IllegalStateException("Execution claim expired or replaced");
  }

  @Override
  @Transactional
  public List<FinalizationItem> finalizationItems(UUID executionId, UUID claimToken) {
    requireClaim(executionId, claimToken);
    return jdbc.query("""
        SELECT id, target_id, protocol_variant_id, status, consolidated_analysis_id
        FROM app.execution_items WHERE execution_id = ? ORDER BY id
        """, (r, n) -> new FinalizationItem(r.getObject("id", UUID.class),
          r.getObject("target_id", UUID.class), r.getObject("protocol_variant_id", UUID.class),
          r.getString("status"), r.getObject("consolidated_analysis_id", UUID.class)), executionId);
  }

  @Override
  @Transactional
  public List<PublishedScope> publishedScopes(UUID executionId, UUID claimToken) {
    requireClaim(executionId, claimToken);
    return readScopes(executionId);
  }

  private List<PublishedScope> readScopes(UUID executionId) {
    return jdbc.query("""
        SELECT scope_type, target_id, protocol_variant_id, metric_snapshot_id
        FROM app.execution_metric_snapshots WHERE execution_id = ?
        """, (r, n) -> new PublishedScope(new MetricScopeKey(r.getString("scope_type"),
          r.getObject("target_id", UUID.class), r.getObject("protocol_variant_id", UUID.class)),
          r.getObject("metric_snapshot_id", UUID.class)), executionId);
  }

  @Override
  @Transactional
  public void publishScope(UUID executionId, UUID claimToken, MetricScopeKey scope, UUID snapshotId) {
    requireClaim(executionId, claimToken);
    var existing = readScopes(executionId).stream().filter(s -> s.scope().equals(scope)).findFirst();
    if (existing.isPresent()) {
      if (!existing.get().metricSnapshotId().equals(snapshotId)) {
        throw new IllegalArgumentException("Published scope is immutable");
      }
      return;
    }
    int inserted = jdbc.update("""
        INSERT INTO app.execution_metric_snapshots
          (id, organization_id, workspace_id, execution_id, metric_snapshot_id,
           scope_type, target_id, protocol_variant_id)
        SELECT ?, organization_id, workspace_id, id, ?, ?, ?, ?
        FROM app.executions WHERE id = ? AND status = 'FINALIZING'
        """, UUID.randomUUID(), snapshotId, scope.scopeType(), scope.targetId(),
        scope.protocolVariantId(), executionId);
    requireChanged(inserted, "Execution is not finalizing");
    touch(executionId);
  }

  @Override
  @Transactional
  public void finish(UUID executionId, UUID claimToken, List<MetricScopeKey> requiredScopes) {
    requireClaim(executionId, claimToken);
    var actual = readScopes(executionId).stream().map(PublishedScope::scope).toList();
    if (requiredScopes.isEmpty() || actual.size() != requiredScopes.size()
        || !new HashSet<>(actual).equals(new HashSet<>(requiredScopes))) {
      throw new IllegalArgumentException("Mandatory execution metric scopes are missing");
    }
    int changed = jdbc.update("""
        UPDATE app.executions SET status = 'COMPLETED', finished_at = clock_timestamp(),
          updated_at = clock_timestamp(), last_orchestration_error_code = NULL
        WHERE id = ? AND status = 'FINALIZING'
          AND logical_samples = (SELECT count(*) FROM app.execution_items
            WHERE execution_id = ? AND status = 'COMPLETED' AND consolidated_analysis_id IS NOT NULL)
        """, executionId, executionId);
    requireChanged(changed, "Execution analyses are not all completed");
  }

  @Override
  @Transactional
  public void failAnalysis(UUID executionId, UUID claimToken, boolean partial) {
    requireClaim(executionId, claimToken);
    jdbc.update("""
        UPDATE app.executions SET status = ?, last_orchestration_error_code = 'ANALYSIS_ITEMS_FAILED',
          finished_at = clock_timestamp(), updated_at = clock_timestamp()
        WHERE id = ? AND status = 'FINALIZING'
        """, partial ? "PARTIAL_FAILED" : "FAILED", executionId);
  }

  private CaptureProgress captureProgress(UUID executionId) {
    int[] counts =
        jdbc.queryForObject(
            """
            SELECT
              count(*) FILTER (
                WHERE item.capture_job_id IS NULL
                  OR job.state IN ('PENDING', 'RETRY_WAIT')
              )::integer,
              count(*) FILTER (WHERE job.state = 'RUNNING')::integer,
              count(*) FILTER (WHERE job.state = 'COMPLETED')::integer,
              count(*) FILTER (WHERE job.state IN ('FAILED', 'CANCELLED'))::integer,
              count(*) FILTER (
                WHERE item.status = 'FAILED' AND item.selected_run_id IS NULL
              )::integer
            FROM app.execution_items item
            LEFT JOIN public.probe_jobs job ON job.id = item.capture_job_id
            WHERE item.execution_id = ?
            """,
            (result, row) ->
                new int[] {
                  result.getInt(1),
                  result.getInt(2),
                  result.getInt(3),
                  result.getInt(4),
                  result.getInt(5)
                },
            executionId);
    List<UUID> selected =
        jdbc.queryForList(
            """
            SELECT selected_run_id
            FROM app.execution_items
            WHERE execution_id = ? AND selected_run_id IS NOT NULL
            ORDER BY created_at, id
            """,
            UUID.class,
            executionId);
    return new CaptureProgress(
        counts[0], counts[1], counts[2], counts[3], counts[4], selected);
  }

  private AnalysisCounts analysisCounts(UUID executionId) {
    return jdbc.queryForObject(
        """
        SELECT
          count(*) FILTER (WHERE analysis_state = 'PENDING')::integer,
          count(*) FILTER (WHERE analysis_state = 'RUNNING')::integer,
          count(*) FILTER (WHERE analysis_state = 'COMPLETED')::integer,
          count(*) FILTER (WHERE analysis_state = 'FAILED')::integer
        FROM app.execution_items WHERE execution_id = ?
        """,
        (result, row) ->
            new AnalysisCounts(
                result.getInt(1), result.getInt(2), result.getInt(3), result.getInt(4)),
        executionId);
  }

  private void touch(UUID executionId) {
    jdbc.update(
        """
        UPDATE app.executions
        SET orchestration_attempts = 0,
            orchestration_available_at = clock_timestamp(),
            last_orchestration_error_code = NULL,
            updated_at = clock_timestamp()
        WHERE id = ?
        """,
        executionId);
  }

  private ExecutionWork executionWork(ResultSet result, int row) throws SQLException {
    return new ExecutionWork(
        result.getObject("id", UUID.class),
        ExecutionState.valueOf(result.getString("status")),
        result.getString("configuration"),
        result.getInt("logical_samples"),
        result.getObject("analysis_context_id", UUID.class),
        result.getString("analysis_context_sha256"),
        result.getObject("analysis_batch_id", UUID.class),
        result.getInt("orchestration_attempts"),
        result.getObject("orchestration_claim_token", UUID.class));
  }

  private CaptureWorkItem captureWorkItem(ResultSet result, int row) throws SQLException {
    return new CaptureWorkItem(
        result.getObject("id", UUID.class),
        result.getObject("execution_id", UUID.class),
        result.getObject("query_revision_id", UUID.class),
        result.getString("target_snapshot"),
        result.getString("protocol_variant_snapshot"));
  }

  private static String analysisState(AnalysisJobState state) {
    return switch (state) {
      case PENDING, RETRYABLE_FAILED -> "PENDING";
      case RUNNING -> "RUNNING";
      case SUCCEEDED -> "COMPLETED";
      case FAILED -> "FAILED";
    };
  }

  private static String itemStatus(AnalysisJobState state) {
    return switch (state) {
      case PENDING, RETRYABLE_FAILED, RUNNING -> "ANALYZING";
      case SUCCEEDED -> "COMPLETED";
      case FAILED -> "FAILED";
    };
  }

  private static void requireChanged(int changed, String message) {
    if (changed != 1) throw new IllegalStateException(message);
  }

  private record AnalysisCounts(int pending, int running, int succeeded, int failed) {}
}
