CREATE TABLE providers (
  id text PRIMARY KEY, active boolean NOT NULL DEFAULT true
);
CREATE TABLE surfaces (
  provider_id text NOT NULL REFERENCES providers(id), id text NOT NULL,
  active boolean NOT NULL DEFAULT true, PRIMARY KEY(provider_id,id)
);
CREATE TABLE models (
  provider_id text NOT NULL, surface_id text NOT NULL, id text NOT NULL,
  active boolean NOT NULL DEFAULT true, web_search_supported boolean NOT NULL,
  PRIMARY KEY(provider_id,surface_id,id),
  FOREIGN KEY(provider_id,surface_id) REFERENCES surfaces(provider_id,id)
);
INSERT INTO providers(id) VALUES ('openai');
INSERT INTO surfaces(provider_id,id) VALUES ('openai','responses-api');

CREATE TABLE queries (id uuid PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE query_revisions (
  id uuid PRIMARY KEY, query_id uuid NOT NULL REFERENCES queries(id), revision integer NOT NULL,
  query_text text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(query_id,revision)
);
CREATE TABLE probe_requests (
  id uuid PRIMARY KEY, idempotency_key varchar(200) NOT NULL UNIQUE, content_sha256 char(64) NOT NULL,
  query_revision_id uuid NOT NULL REFERENCES query_revisions(id),
  specification jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE probe_jobs (
  id uuid PRIMARY KEY, request_id uuid NOT NULL REFERENCES probe_requests(id),
  target_index integer NOT NULL, replicate_index integer NOT NULL,
  provider_id text NOT NULL, surface_id text NOT NULL, model_id text NOT NULL,
  credential_profile_id text NOT NULL, snapshot jsonb NOT NULL,
  state text NOT NULL CHECK(state IN ('PENDING','RUNNING','RETRY_WAIT','COMPLETED','FAILED','CANCELLED')),
  attempt_number integer NOT NULL DEFAULT 0, max_attempts integer NOT NULL, timeout_seconds integer NOT NULL,
  cancel_requested boolean NOT NULL DEFAULT false,
  available_at timestamptz NOT NULL DEFAULT clock_timestamp(), lease_until timestamptz,
  reservation_token uuid, worker_id text,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), finished_at timestamptz,
  UNIQUE(request_id,target_index,replicate_index),
  FOREIGN KEY(provider_id,surface_id,model_id) REFERENCES models(provider_id,surface_id,id)
);
CREATE INDEX jobs_eligible ON probe_jobs(available_at,created_at,id) WHERE state IN ('PENDING','RETRY_WAIT');
CREATE INDEX jobs_request ON probe_jobs(request_id,id);
CREATE INDEX jobs_lease ON probe_jobs(lease_until) WHERE state='RUNNING';
CREATE TABLE probe_artifacts (
  id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES probe_jobs(id), attempt_number integer NOT NULL,
  kind text NOT NULL CHECK(kind IN ('REQUEST','RESPONSE')),
  body bytea NOT NULL, byte_length bigint NOT NULL, content_type text NOT NULL,
  headers jsonb NOT NULL, sha256 char(64) NOT NULL,
  sanitization_version text NOT NULL, sanitized boolean NOT NULL,
  hash_scope text NOT NULL CHECK(hash_scope IN ('CAPTURED_BODY','SANITIZED_BODY')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(job_id,attempt_number,kind), CHECK(byte_length=octet_length(body))
);
CREATE TABLE execution_attempts (
  job_id uuid NOT NULL REFERENCES probe_jobs(id), attempt_number integer NOT NULL,
  reservation_token uuid NOT NULL, request_artifact_id uuid NOT NULL REFERENCES probe_artifacts(id),
  started_at timestamptz NOT NULL, adapter_version text NOT NULL,
  engine_version text NOT NULL, runtime_build text NOT NULL, endpoint text NOT NULL,
  PRIMARY KEY(job_id,attempt_number)
);
CREATE TABLE probe_runs (
  id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES probe_jobs(id), request_id uuid NOT NULL REFERENCES probe_requests(id),
  attempt_number integer NOT NULL, outcome text NOT NULL, http_status integer,
  started_at timestamptz NOT NULL, finished_at timestamptz NOT NULL, elapsed_ms bigint,
  request_artifact_id uuid NOT NULL REFERENCES probe_artifacts(id),
  response_artifact_id uuid REFERENCES probe_artifacts(id),
  record jsonb NOT NULL, canonical_record text NOT NULL, record_sha256 char(64) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(job_id,attempt_number), FOREIGN KEY(job_id,attempt_number) REFERENCES execution_attempts(job_id,attempt_number)
);
CREATE INDEX runs_job ON probe_runs(job_id,attempt_number);
CREATE INDEX runs_request ON probe_runs(request_id,created_at,id);
CREATE TABLE credential_limits (
  profile_id text PRIMARY KEY, window_started_at timestamptz NOT NULL, starts integer NOT NULL
);

CREATE FUNCTION reject_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Historical evidence is append-only' USING ERRCODE='23514'; END $$;
CREATE TRIGGER immutable_revisions BEFORE UPDATE OR DELETE ON query_revisions FOR EACH ROW EXECUTE FUNCTION reject_evidence_mutation();
CREATE TRIGGER immutable_artifacts BEFORE UPDATE OR DELETE ON probe_artifacts FOR EACH ROW EXECUTE FUNCTION reject_evidence_mutation();
CREATE TRIGGER immutable_runs BEFORE UPDATE OR DELETE ON probe_runs FOR EACH ROW EXECUTE FUNCTION reject_evidence_mutation();
CREATE TRIGGER immutable_attempts BEFORE UPDATE OR DELETE ON execution_attempts FOR EACH ROW EXECUTE FUNCTION reject_evidence_mutation();
