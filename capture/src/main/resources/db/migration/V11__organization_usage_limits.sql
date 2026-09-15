CREATE TABLE app.organization_usage_limits (
  organization_id uuid PRIMARY KEY REFERENCES app.organizations(id),
  max_logical_samples integer NOT NULL CHECK (max_logical_samples BETWEEN 1 AND 1000),
  max_concurrent_executions integer NOT NULL CHECK (max_concurrent_executions > 0),
  daily_capture_calls integer NOT NULL CHECK (daily_capture_calls > 0),
  monthly_capture_calls integer NOT NULL CHECK (monthly_capture_calls > 0)
);
CREATE INDEX usage_ledger_organization_time ON app.usage_ledger(organization_id, created_at);

-- Conservatively reserve legacy in-flight executions before enabling quota enforcement.
-- Historical attempts with unknown dispatch remain held instead of inventing charges.
INSERT INTO app.usage_ledger(id, organization_id, workspace_id, execution_id, execution_item_id,
    idempotency_key, event_type, provider_id, requested_model, usage)
SELECT gen_random_uuid(), i.organization_id, i.workspace_id, i.execution_id, i.id,
    'reserve:' || i.id, 'RESERVED', i.target_snapshot->>'provider', i.target_snapshot->>'requestedModel',
    jsonb_build_object('reserved_capture_calls', GREATEST(3, COALESCE(j.max_attempts,3)),
      'basis','legacy_inflight_maximum_attempts')
FROM app.execution_items i JOIN app.executions e ON e.id = i.execution_id
LEFT JOIN public.probe_jobs j ON j.id = i.capture_job_id
WHERE e.status IN ('CREATED','QUEUED','CAPTURING','ANALYZING','FINALIZING')
  AND i.target_snapshot->>'provider' IS NOT NULL
  AND i.target_snapshot->>'requestedModel' IS NOT NULL
ON CONFLICT (organization_id,idempotency_key) DO NOTHING;
