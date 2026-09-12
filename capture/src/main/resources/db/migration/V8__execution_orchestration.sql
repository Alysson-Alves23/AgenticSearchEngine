ALTER TABLE app.executions
  ADD COLUMN analysis_context_id uuid,
  ADD COLUMN analysis_context_sha256 char(64),
  ADD COLUMN orchestration_attempts integer NOT NULL DEFAULT 0 CHECK (
    orchestration_attempts >= 0
  ),
  ADD COLUMN orchestration_available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  ADD COLUMN last_orchestration_error_code text,
  ADD COLUMN updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  ADD CONSTRAINT executions_analysis_context_pair CHECK (
    (analysis_context_id IS NULL AND analysis_context_sha256 IS NULL)
    OR (
      analysis_context_id IS NOT NULL
      AND analysis_context_sha256 ~ '^[0-9a-f]{64}$'
    )
  );

CREATE INDEX executions_orchestration_ready
  ON app.executions(orchestration_available_at, updated_at, created_at, id)
  WHERE status IN ('CREATED', 'QUEUED', 'CAPTURING', 'ANALYZING');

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
    OR (
      OLD.analysis_context_id IS NOT NULL
      AND (
        NEW.analysis_context_id IS DISTINCT FROM OLD.analysis_context_id
        OR NEW.analysis_context_sha256 IS DISTINCT FROM OLD.analysis_context_sha256
      )
    )
    OR (
      OLD.analysis_batch_id IS NOT NULL
      AND NEW.analysis_batch_id IS DISTINCT FROM OLD.analysis_batch_id
    )
  THEN
    RAISE EXCEPTION 'Execution configuration is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION app.protect_execution_item_identity()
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
    OR (
      OLD.capture_request_id IS NOT NULL
      AND NEW.capture_request_id IS DISTINCT FROM OLD.capture_request_id
    )
    OR (
      OLD.capture_job_id IS NOT NULL
      AND NEW.capture_job_id IS DISTINCT FROM OLD.capture_job_id
    )
    OR (
      OLD.capture_run_id IS NOT NULL
      AND NEW.capture_run_id IS DISTINCT FROM OLD.capture_run_id
    )
    OR (
      OLD.selected_run_id IS NOT NULL
      AND NEW.selected_run_id IS DISTINCT FROM OLD.selected_run_id
    )
    OR (
      OLD.consolidated_analysis_id IS NOT NULL
      AND NEW.consolidated_analysis_id IS DISTINCT FROM OLD.consolidated_analysis_id
    )
  THEN
    RAISE EXCEPTION 'Execution item identity is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;
