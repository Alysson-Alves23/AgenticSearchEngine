package dev.agentvisibility.workflow.infrastructure;

import dev.agentvisibility.workflow.application.ApplicationExecutionRepository;
import dev.agentvisibility.workflow.domain.ApplicationExecution;
import dev.agentvisibility.workflow.domain.ExecutionState;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcApplicationExecutionRepository implements ApplicationExecutionRepository {
  private final JdbcTemplate jdbc;
  private final dev.agentvisibility.usage.infrastructure.JdbcUsageLedger usage;
  private final dev.agentvisibility.shared.CaptureSettings settings;

  public JdbcApplicationExecutionRepository(JdbcTemplate jdbc, dev.agentvisibility.usage.infrastructure.JdbcUsageLedger usage, dev.agentvisibility.shared.CaptureSettings settings) {
    this.jdbc = jdbc;
    this.usage = usage;
    this.settings = settings;
  }

  @Override
  public void lockIdempotencyKey(UUID workspaceId, String idempotencyKey) {
    jdbc.queryForList(
        "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))",
        workspaceId + "\n" + idempotencyKey);
  }

  @Override
  public Optional<ApplicationExecution> existing(UUID workspaceId, String idempotencyKey) {
    return jdbc.query(
            """
            SELECT id, organization_id, workspace_id, created_by_user_id,
                   idempotency_key, request_sha256, status, configuration,
                   canonical_configuration, configuration_sha256, repetitions,
                   logical_samples, created_at
            FROM app.executions
            WHERE workspace_id = ? AND idempotency_key = ?
            """,
            this::execution,
            workspaceId,
            idempotencyKey)
        .stream()
        .findFirst();
  }

  @Override
  public ApplicationExecution create(NewExecution value) {
    jdbc.update(
        """
        INSERT INTO app.executions (
          id, organization_id, workspace_id, created_by_user_id,
          idempotency_key, request_sha256, status, configuration,
          canonical_configuration, configuration_sha256, repetitions,
          logical_samples, locale, analysis_profile, created_at, capture_queued
        ) VALUES (?, ?, ?, ?, ?, ?, 'CREATED', ?::jsonb, ?, ?, ?, ?, ?::jsonb, ?::jsonb, ?, ?)
        """,
        value.id(),
        value.organizationId(),
        value.workspaceId(),
        value.createdByUserId(),
        value.idempotencyKey(),
        value.requestSha256(),
        value.configurationJson(),
        value.canonicalConfiguration(),
        value.configurationSha256(),
        value.repetitions(),
        value.logicalSamples(),
        value.localeJson(),
        value.analysisProfileJson(),
        Timestamp.from(value.createdAt()),
        value.logicalSamples());
    for (NewExecutionItem item : value.items()) {
      jdbc.update(
          """
          INSERT INTO app.execution_items (
            id, organization_id, workspace_id, execution_id,
            workspace_query_id, query_revision_id, target_id,
            protocol_variant_id, repetition_index, status,
            target_snapshot, protocol_variant_snapshot
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PLANNED', ?::jsonb, ?::jsonb)
          """,
          item.id(),
          value.organizationId(),
          value.workspaceId(),
          value.id(),
          item.workspaceQueryId(),
          item.queryRevisionId(),
          item.targetId(),
          item.protocolVariantId(),
          item.replicationIndex(),
          item.targetSnapshotJson(),
          item.protocolVariantSnapshotJson());
    }
    usage.reserve(value, settings.maxAttempts());
    return existing(value.workspaceId(), value.idempotencyKey()).orElseThrow();
  }

  @Override
  public Optional<ExecutionDetail> detail(UUID workspaceId, UUID executionId) {
    return jdbc.query("SELECT * FROM app.executions WHERE workspace_id = ? AND id = ?",
        this::detailRow, workspaceId, executionId).stream().findFirst();
  }

  @Override
  public java.util.List<ExecutionDetail> list(UUID workspaceId, int limit, int offset) {
    return jdbc.query("SELECT * FROM app.executions WHERE workspace_id = ? ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        this::detailRow, workspaceId, limit, offset);
  }

  private ExecutionDetail detailRow(ResultSet r, int row) throws SQLException {
    return new ExecutionDetail(r.getObject("id", UUID.class), r.getObject("workspace_id", UUID.class),
        ExecutionState.valueOf(r.getString("status")), r.getInt("logical_samples"), r.getInt("repetitions"),
        new CaptureCounts(r.getInt("capture_queued"), r.getInt("capture_running"), r.getInt("capture_succeeded"), r.getInt("capture_failed")),
        new AnalysisCounts(r.getInt("analysis_pending"), r.getInt("analysis_running"), r.getInt("analysis_succeeded"), r.getInt("analysis_failed")),
        instant(r, "created_at"), instant(r, "queued_at"), instant(r, "started_at"), instant(r, "finished_at"),
        r.getString("last_orchestration_error_code"));
  }

  private static java.time.Instant instant(ResultSet r, String column) throws SQLException {
    var timestamp = r.getTimestamp(column);
    return timestamp == null ? null : timestamp.toInstant();
  }

  private ApplicationExecution execution(ResultSet result, int row) throws SQLException {
    return new ApplicationExecution(
        result.getObject("id", UUID.class),
        result.getObject("organization_id", UUID.class),
        result.getObject("workspace_id", UUID.class),
        result.getObject("created_by_user_id", UUID.class),
        result.getString("idempotency_key"),
        result.getString("request_sha256"),
        ExecutionState.valueOf(result.getString("status")),
        result.getString("configuration"),
        result.getString("canonical_configuration"),
        result.getString("configuration_sha256"),
        result.getInt("repetitions"),
        result.getInt("logical_samples"),
        result.getTimestamp("created_at").toInstant());
  }
}
