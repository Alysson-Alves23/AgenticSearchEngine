package dev.agentvisibility.workflow.infrastructure;

import dev.agentvisibility.shared.Json;
import dev.agentvisibility.workflow.application.ExecutionResultRepository;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.TargetSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.ProtocolVariantSnapshot;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcExecutionResultRepository implements ExecutionResultRepository {
  private final JdbcTemplate jdbc;
  private final Json json;
  public JdbcExecutionResultRepository(JdbcTemplate jdbc, Json json) { this.jdbc = jdbc; this.json = json; }

  public List<Scope> scopes(UUID workspaceId, UUID executionId) {
    return jdbc.query("""
        SELECT scope_type, target_id, protocol_variant_id, metric_snapshot_id
        FROM app.execution_metric_snapshots WHERE workspace_id = ? AND execution_id = ?
        ORDER BY scope_type, target_id, protocol_variant_id
        """, (r,n) -> new Scope(r.getString("scope_type"), r.getObject("target_id", UUID.class),
          r.getObject("protocol_variant_id", UUID.class), r.getObject("metric_snapshot_id", UUID.class)), workspaceId, executionId);
  }

  public Optional<Sample> sample(UUID workspaceId, UUID executionId, UUID runId) {
    return jdbc.query("""
        SELECT i.*, q.revision FROM app.execution_items i
        JOIN public.query_revisions q ON q.id = i.query_revision_id
        WHERE i.workspace_id = ? AND i.execution_id = ? AND i.selected_run_id = ?
        """, (r,n) -> new Sample(r.getObject("id", UUID.class), r.getObject("selected_run_id", UUID.class),
          r.getObject("consolidated_analysis_id", UUID.class), r.getObject("query_revision_id", UUID.class),
          r.getInt("revision"), r.getInt("repetition_index"),
          json.read(r.getString("target_snapshot"), TargetSnapshot.class),
          json.read(r.getString("protocol_variant_snapshot"), ProtocolVariantSnapshot.class)),
          workspaceId, executionId, runId).stream().findFirst();
  }
}
