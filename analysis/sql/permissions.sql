-- Run this as a database administrator after creating the runtime role.
-- Replace analysis_runtime with the actual login role used by Python.
-- Alembic must run with a separate migration owner and must not execute this
-- file: grants on public.* are intentionally outside analysis migrations.

GRANT USAGE ON SCHEMA public TO analysis_runtime;
GRANT SELECT ON public.probe_runs, public.probe_artifacts, public.probe_jobs
  TO analysis_runtime;

GRANT USAGE ON SCHEMA analysis TO analysis_runtime;
GRANT SELECT, INSERT ON analysis.probe_normalizations TO analysis_runtime;
REVOKE UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
  ON analysis.probe_normalizations FROM analysis_runtime;
GRANT SELECT, INSERT ON analysis.probe_analyses TO analysis_runtime;
REVOKE UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
  ON analysis.probe_analyses FROM analysis_runtime;
GRANT SELECT, INSERT ON analysis.metric_snapshots TO analysis_runtime;
REVOKE UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
  ON analysis.metric_snapshots FROM analysis_runtime;
GRANT SELECT, INSERT ON analysis.analysis_contexts TO analysis_runtime;
REVOKE UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
  ON analysis.analysis_contexts FROM analysis_runtime;
