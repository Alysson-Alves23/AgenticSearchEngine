CREATE UNIQUE INDEX workspace_entities_one_active_owned
  ON app.workspace_entities(workspace_id)
  WHERE role = 'OWNED' AND state = 'ACTIVE';

ALTER TABLE app.executions
  ADD COLUMN logical_samples integer NOT NULL DEFAULT 0 CHECK (logical_samples >= 0),
  ADD COLUMN capture_queued integer NOT NULL DEFAULT 0 CHECK (capture_queued >= 0),
  ADD COLUMN capture_running integer NOT NULL DEFAULT 0 CHECK (capture_running >= 0),
  ADD COLUMN capture_succeeded integer NOT NULL DEFAULT 0 CHECK (capture_succeeded >= 0),
  ADD COLUMN capture_failed integer NOT NULL DEFAULT 0 CHECK (capture_failed >= 0),
  ADD COLUMN analysis_pending integer NOT NULL DEFAULT 0 CHECK (analysis_pending >= 0),
  ADD COLUMN analysis_running integer NOT NULL DEFAULT 0 CHECK (analysis_running >= 0),
  ADD COLUMN analysis_succeeded integer NOT NULL DEFAULT 0 CHECK (analysis_succeeded >= 0),
  ADD COLUMN analysis_failed integer NOT NULL DEFAULT 0 CHECK (analysis_failed >= 0),
  ADD COLUMN analysis_batch_id uuid;

ALTER TABLE app.execution_items
  ADD COLUMN target_snapshot jsonb CHECK (
    target_snapshot IS NULL OR jsonb_typeof(target_snapshot) = 'object'
  ),
  ADD COLUMN protocol_variant_snapshot jsonb CHECK (
    protocol_variant_snapshot IS NULL OR jsonb_typeof(protocol_variant_snapshot) = 'object'
  ),
  ADD COLUMN selected_run_id uuid REFERENCES public.probe_runs(id),
  ADD COLUMN analysis_state text NOT NULL DEFAULT 'PENDING' CHECK (
    analysis_state IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'NOT_APPLICABLE')
  ),
  ADD COLUMN consolidated_analysis_id uuid;

CREATE INDEX execution_items_analysis_pending
  ON app.execution_items(execution_id, analysis_state, created_at, id)
  WHERE analysis_state IN ('PENDING', 'RUNNING');

CREATE OR REPLACE FUNCTION app.protect_execution_configuration()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
    OR NEW.workspace_id IS DISTINCT FROM OLD.workspace_id
    OR NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id
    OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
    OR NEW.request_sha256 IS DISTINCT FROM OLD.request_sha256
    OR NEW.configuration IS DISTINCT FROM OLD.configuration
    OR NEW.canonical_configuration IS DISTINCT FROM OLD.canonical_configuration
    OR NEW.configuration_sha256 IS DISTINCT FROM OLD.configuration_sha256
    OR NEW.repetitions IS DISTINCT FROM OLD.repetitions
    OR NEW.logical_samples IS DISTINCT FROM OLD.logical_samples
    OR NEW.locale IS DISTINCT FROM OLD.locale
    OR NEW.analysis_profile IS DISTINCT FROM OLD.analysis_profile
    OR NEW.created_at IS DISTINCT FROM OLD.created_at
  THEN
    RAISE EXCEPTION 'Execution configuration is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE FUNCTION app.protect_execution_item_identity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id
    OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
    OR NEW.workspace_id IS DISTINCT FROM OLD.workspace_id
    OR NEW.execution_id IS DISTINCT FROM OLD.execution_id
    OR NEW.workspace_query_id IS DISTINCT FROM OLD.workspace_query_id
    OR NEW.query_revision_id IS DISTINCT FROM OLD.query_revision_id
    OR NEW.target_id IS DISTINCT FROM OLD.target_id
    OR NEW.protocol_variant_id IS DISTINCT FROM OLD.protocol_variant_id
    OR NEW.repetition_index IS DISTINCT FROM OLD.repetition_index
    OR NEW.target_snapshot IS DISTINCT FROM OLD.target_snapshot
    OR NEW.protocol_variant_snapshot IS DISTINCT FROM OLD.protocol_variant_snapshot
    OR NEW.created_at IS DISTINCT FROM OLD.created_at
  THEN
    RAISE EXCEPTION 'Execution item identity is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER immutable_execution_item_identity
BEFORE UPDATE ON app.execution_items
FOR EACH ROW EXECUTE FUNCTION app.protect_execution_item_identity();
