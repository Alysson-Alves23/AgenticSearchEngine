-- One immutable snapshot per execution scope, including NULL dimension keys.
CREATE UNIQUE INDEX execution_metric_scope_once
  ON app.execution_metric_snapshots(execution_id, scope_type, target_id, protocol_variant_id)
  NULLS NOT DISTINCT;

CREATE INDEX executions_finalization_ready
  ON app.executions(orchestration_available_at, updated_at, created_at, id)
  WHERE status = 'FINALIZING';
