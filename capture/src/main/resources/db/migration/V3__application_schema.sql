CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE app.users (
  id uuid PRIMARY KEY,
  email text NOT NULL CHECK (btrim(email) <> ''),
  normalized_email text NOT NULL UNIQUE CHECK (normalized_email = lower(btrim(normalized_email))),
  password_hash text NOT NULL CHECK (length(password_hash) >= 20),
  display_name text NOT NULL CHECK (btrim(display_name) <> ''),
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'DISABLED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE app.organizations (
  id uuid PRIMARY KEY,
  name text NOT NULL CHECK (btrim(name) <> ''),
  slug text NOT NULL UNIQUE CHECK (slug = lower(btrim(slug)) AND slug <> ''),
  created_by_user_id uuid NOT NULL REFERENCES app.users(id),
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'DISABLED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE app.organization_memberships (
  organization_id uuid NOT NULL REFERENCES app.organizations(id),
  user_id uuid NOT NULL REFERENCES app.users(id),
  role text NOT NULL CHECK (role IN ('OWNER', 'ADMIN', 'MEMBER')),
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'DISABLED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (organization_id, user_id)
);

CREATE INDEX organization_memberships_user
  ON app.organization_memberships(user_id, organization_id);

CREATE TABLE app.workspaces (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES app.organizations(id),
  name text NOT NULL CHECK (btrim(name) <> ''),
  slug text NOT NULL CHECK (slug = lower(btrim(slug)) AND slug <> ''),
  created_by_user_id uuid NOT NULL,
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'ARCHIVED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (organization_id, slug),
  UNIQUE (id, organization_id),
  FOREIGN KEY (organization_id, created_by_user_id)
    REFERENCES app.organization_memberships(organization_id, user_id)
);

CREATE INDEX workspaces_organization
  ON app.workspaces(organization_id, created_at, id);

CREATE TABLE app.workspace_entities (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL REFERENCES app.workspaces(id),
  canonical_name text NOT NULL CHECK (btrim(canonical_name) <> ''),
  canonical_name_key text NOT NULL CHECK (btrim(canonical_name_key) <> ''),
  role text NOT NULL CHECK (role IN ('OWNED', 'COMPETITOR')),
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'ARCHIVED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (workspace_id, canonical_name_key),
  UNIQUE (id, workspace_id)
);

CREATE INDEX workspace_entities_workspace
  ON app.workspace_entities(workspace_id, state, created_at, id);

CREATE TABLE app.workspace_entity_aliases (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL,
  entity_id uuid NOT NULL,
  alias text NOT NULL CHECK (btrim(alias) <> ''),
  alias_key text NOT NULL CHECK (btrim(alias_key) <> ''),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (entity_id, alias_key),
  FOREIGN KEY (entity_id, workspace_id)
    REFERENCES app.workspace_entities(id, workspace_id)
);

CREATE INDEX workspace_entity_aliases_workspace
  ON app.workspace_entity_aliases(workspace_id, entity_id, created_at, id);

CREATE TABLE app.workspace_entity_domains (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL,
  entity_id uuid NOT NULL,
  domain text NOT NULL CHECK (btrim(domain) <> ''),
  domain_key text NOT NULL CHECK (domain_key = lower(btrim(domain_key)) AND domain_key <> ''),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (entity_id, domain_key),
  FOREIGN KEY (entity_id, workspace_id)
    REFERENCES app.workspace_entities(id, workspace_id)
);

CREATE INDEX workspace_entity_domains_workspace
  ON app.workspace_entity_domains(workspace_id, entity_id, created_at, id);

CREATE TABLE app.workspace_queries (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL REFERENCES app.workspaces(id),
  query_id uuid NOT NULL REFERENCES public.queries(id),
  label text,
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'ARCHIVED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (workspace_id, query_id),
  UNIQUE (id, workspace_id)
);

CREATE INDEX workspace_queries_workspace
  ON app.workspace_queries(workspace_id, state, created_at, id);

CREATE TABLE app.workspace_targets (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL REFERENCES app.workspaces(id),
  provider_id text NOT NULL,
  surface_id text NOT NULL,
  model_id text NOT NULL,
  credential_profile_id text NOT NULL CHECK (btrim(credential_profile_id) <> ''),
  options jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(options) = 'object'),
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'ARCHIVED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (workspace_id, provider_id, surface_id, model_id, credential_profile_id),
  UNIQUE (id, workspace_id),
  FOREIGN KEY (provider_id, surface_id, model_id)
    REFERENCES public.models(provider_id, surface_id, id)
);

CREATE INDEX workspace_targets_workspace
  ON app.workspace_targets(workspace_id, state, created_at, id);

CREATE TABLE app.workspace_protocol_variants (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL REFERENCES app.workspaces(id),
  protocol_key text NOT NULL CHECK (btrim(protocol_key) <> ''),
  version text NOT NULL CHECK (btrim(version) <> ''),
  instructions text,
  web_search text NOT NULL CHECK (web_search IN ('OFF', 'AUTO', 'REQUIRED')),
  max_output_tokens integer NOT NULL CHECK (max_output_tokens > 0),
  state text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'ARCHIVED')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (workspace_id, protocol_key, version),
  UNIQUE (id, workspace_id)
);

CREATE INDEX workspace_protocol_variants_workspace
  ON app.workspace_protocol_variants(workspace_id, state, created_at, id);

CREATE TABLE app.executions (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  workspace_id uuid NOT NULL,
  created_by_user_id uuid NOT NULL REFERENCES app.users(id),
  idempotency_key varchar(200) NOT NULL CHECK (btrim(idempotency_key) <> ''),
  request_sha256 char(64) NOT NULL CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
  status text NOT NULL CHECK (
    status IN (
      'CREATED',
      'QUEUED',
      'CAPTURING',
      'ANALYZING',
      'FINALIZING',
      'COMPLETED',
      'PARTIAL_FAILED',
      'FAILED',
      'CANCELLED'
    )
  ),
  configuration jsonb NOT NULL CHECK (jsonb_typeof(configuration) = 'object'),
  canonical_configuration text NOT NULL,
  configuration_sha256 char(64) NOT NULL CHECK (configuration_sha256 ~ '^[0-9a-f]{64}$'),
  repetitions integer NOT NULL CHECK (repetitions > 0),
  locale jsonb NOT NULL CHECK (jsonb_typeof(locale) = 'object'),
  analysis_profile jsonb NOT NULL CHECK (jsonb_typeof(analysis_profile) = 'object'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  queued_at timestamptz,
  started_at timestamptz,
  finished_at timestamptz,
  UNIQUE (workspace_id, idempotency_key),
  UNIQUE (id, organization_id, workspace_id),
  FOREIGN KEY (workspace_id, organization_id)
    REFERENCES app.workspaces(id, organization_id)
);

CREATE INDEX executions_workspace
  ON app.executions(workspace_id, created_at DESC, id DESC);
CREATE INDEX executions_status
  ON app.executions(status, created_at, id)
  WHERE status NOT IN ('COMPLETED', 'PARTIAL_FAILED', 'FAILED', 'CANCELLED');

CREATE TABLE app.execution_items (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  workspace_id uuid NOT NULL,
  execution_id uuid NOT NULL,
  workspace_query_id uuid NOT NULL,
  query_revision_id uuid NOT NULL REFERENCES public.query_revisions(id),
  target_id uuid NOT NULL,
  protocol_variant_id uuid NOT NULL,
  repetition_index integer NOT NULL CHECK (repetition_index >= 0),
  status text NOT NULL CHECK (
    status IN (
      'PLANNED',
      'QUEUED',
      'CAPTURING',
      'CAPTURED',
      'ANALYZING',
      'COMPLETED',
      'FAILED',
      'CANCELLED'
    )
  ),
  capture_request_id uuid REFERENCES public.probe_requests(id),
  capture_job_id uuid REFERENCES public.probe_jobs(id),
  capture_run_id uuid REFERENCES public.probe_runs(id),
  failure jsonb CHECK (failure IS NULL OR jsonb_typeof(failure) = 'object'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  started_at timestamptz,
  finished_at timestamptz,
  UNIQUE (
    execution_id,
    workspace_query_id,
    target_id,
    protocol_variant_id,
    repetition_index
  ),
  UNIQUE (id, execution_id, organization_id, workspace_id),
  FOREIGN KEY (execution_id, organization_id, workspace_id)
    REFERENCES app.executions(id, organization_id, workspace_id),
  FOREIGN KEY (workspace_query_id, workspace_id)
    REFERENCES app.workspace_queries(id, workspace_id),
  FOREIGN KEY (target_id, workspace_id)
    REFERENCES app.workspace_targets(id, workspace_id),
  FOREIGN KEY (protocol_variant_id, workspace_id)
    REFERENCES app.workspace_protocol_variants(id, workspace_id)
);

CREATE INDEX execution_items_execution
  ON app.execution_items(execution_id, status, created_at, id);
CREATE INDEX execution_items_capture_run
  ON app.execution_items(capture_run_id)
  WHERE capture_run_id IS NOT NULL;

CREATE TABLE app.execution_metric_snapshots (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  workspace_id uuid NOT NULL,
  execution_id uuid NOT NULL,
  metric_snapshot_id uuid NOT NULL,
  scope_type text NOT NULL CHECK (
    scope_type IN ('OVERALL', 'TARGET', 'PROTOCOL_VARIANT', 'TARGET_PROTOCOL_VARIANT')
  ),
  target_id uuid,
  protocol_variant_id uuid,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (execution_id, organization_id, workspace_id)
    REFERENCES app.executions(id, organization_id, workspace_id),
  FOREIGN KEY (target_id, workspace_id)
    REFERENCES app.workspace_targets(id, workspace_id),
  FOREIGN KEY (protocol_variant_id, workspace_id)
    REFERENCES app.workspace_protocol_variants(id, workspace_id),
  CHECK (
    (scope_type = 'OVERALL' AND target_id IS NULL AND protocol_variant_id IS NULL)
    OR (scope_type = 'TARGET' AND target_id IS NOT NULL AND protocol_variant_id IS NULL)
    OR (
      scope_type = 'PROTOCOL_VARIANT'
      AND target_id IS NULL
      AND protocol_variant_id IS NOT NULL
    )
    OR (
      scope_type = 'TARGET_PROTOCOL_VARIANT'
      AND target_id IS NOT NULL
      AND protocol_variant_id IS NOT NULL
    )
  )
);

CREATE UNIQUE INDEX execution_metric_snapshots_identity
  ON app.execution_metric_snapshots(
    execution_id,
    scope_type,
    target_id,
    protocol_variant_id,
    metric_snapshot_id
  ) NULLS NOT DISTINCT;

CREATE INDEX execution_metric_snapshots_execution
  ON app.execution_metric_snapshots(execution_id, scope_type, created_at, id);

CREATE TABLE app.usage_ledger (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  workspace_id uuid NOT NULL,
  execution_id uuid NOT NULL,
  execution_item_id uuid,
  capture_run_id uuid REFERENCES public.probe_runs(id),
  idempotency_key varchar(200) NOT NULL CHECK (btrim(idempotency_key) <> ''),
  event_type text NOT NULL CHECK (event_type IN ('RESERVED', 'COMMITTED', 'RELEASED', 'ADJUSTED')),
  provider_id text NOT NULL CHECK (btrim(provider_id) <> ''),
  requested_model text NOT NULL CHECK (btrim(requested_model) <> ''),
  usage jsonb NOT NULL CHECK (jsonb_typeof(usage) = 'object'),
  estimated_amount_micros bigint CHECK (estimated_amount_micros IS NULL OR estimated_amount_micros >= 0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (organization_id, idempotency_key),
  FOREIGN KEY (execution_id, organization_id, workspace_id)
    REFERENCES app.executions(id, organization_id, workspace_id),
  FOREIGN KEY (execution_item_id, execution_id, organization_id, workspace_id)
    REFERENCES app.execution_items(id, execution_id, organization_id, workspace_id)
);

CREATE INDEX usage_ledger_workspace
  ON app.usage_ledger(workspace_id, created_at, id);
CREATE INDEX usage_ledger_execution
  ON app.usage_ledger(execution_id, created_at, id);

CREATE FUNCTION app.protect_execution_configuration()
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
    OR NEW.locale IS DISTINCT FROM OLD.locale
    OR NEW.analysis_profile IS DISTINCT FROM OLD.analysis_profile
    OR NEW.created_at IS DISTINCT FROM OLD.created_at
  THEN
    RAISE EXCEPTION 'Execution configuration is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER immutable_execution_configuration
BEFORE UPDATE ON app.executions
FOR EACH ROW EXECUTE FUNCTION app.protect_execution_configuration();

CREATE FUNCTION app.reject_append_only_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'Application history is append-only' USING ERRCODE = '23514';
END
$$;

CREATE TRIGGER immutable_execution_metric_snapshots
BEFORE UPDATE OR DELETE ON app.execution_metric_snapshots
FOR EACH ROW EXECUTE FUNCTION app.reject_append_only_mutation();

CREATE TRIGGER immutable_usage_ledger
BEFORE UPDATE OR DELETE ON app.usage_ledger
FOR EACH ROW EXECUTE FUNCTION app.reject_append_only_mutation();
