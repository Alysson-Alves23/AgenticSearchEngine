-- Deterministic Capture evidence used only by PostgreSQL integration tests.
-- The rows follow the immutable Capture schema and deliberately provide three
-- pending normalization inputs so tests remain independent of collection order.

BEGIN;

INSERT INTO public.models (
  provider_id,
  surface_id,
  id,
  active,
  web_search_supported
) VALUES (
  'gemini',
  'generate-content',
  'gemini-test-model',
  true,
  true
) ON CONFLICT DO NOTHING;

INSERT INTO public.queries (id, created_at) VALUES
  ('10000000-0000-0000-0000-000000000001', '2026-01-01T00:00:00Z')
ON CONFLICT DO NOTHING;

INSERT INTO public.query_revisions (
  id,
  query_id,
  revision,
  query_text,
  created_at
) VALUES (
  '10000000-0000-0000-0000-000000000011',
  '10000000-0000-0000-0000-000000000001',
  1,
  'Qual CRM devo escolher?',
  '2026-01-01T00:00:01Z'
) ON CONFLICT DO NOTHING;

INSERT INTO public.probe_requests (
  id,
  idempotency_key,
  content_sha256,
  query_revision_id,
  specification,
  created_at
) VALUES (
  '10000000-0000-0000-0000-000000000021',
  'analysis-postgres-fixture-v1',
  repeat('1', 64),
  '10000000-0000-0000-0000-000000000011',
  '{"repetitions":3,"protocol":{"id":"analysis-test","version":"1.0","webSearch":"OFF"}}'::jsonb,
  '2026-01-01T00:00:02Z'
) ON CONFLICT DO NOTHING;

INSERT INTO public.probe_jobs (
  id,
  request_id,
  target_index,
  replicate_index,
  provider_id,
  surface_id,
  model_id,
  credential_profile_id,
  snapshot,
  state,
  attempt_number,
  max_attempts,
  timeout_seconds,
  available_at,
  created_at,
  finished_at
) VALUES
  (
    '10000000-0000-0000-0000-000000000031',
    '10000000-0000-0000-0000-000000000021',
    0,
    0,
    'gemini',
    'generate-content',
    'gemini-test-model',
    'gemini-test',
    '{"queryId":"10000000-0000-0000-0000-000000000001","queryRevisionId":"10000000-0000-0000-0000-000000000011","queryText":"Qual CRM devo escolher?","target":{"provider":"gemini","surface":"generate-content","model":"gemini-test-model"},"protocol":{"id":"analysis-test","version":"1.0","webSearch":"OFF"},"locale":{"language":"pt-BR","country":"BR","timezone":"America/Sao_Paulo"}}'::jsonb,
    'COMPLETED', 1, 1, 30,
    '2026-01-01T00:00:03Z',
    '2026-01-01T00:00:03Z',
    '2026-01-01T00:00:06Z'
  ),
  (
    '10000000-0000-0000-0000-000000000032',
    '10000000-0000-0000-0000-000000000021',
    1,
    0,
    'gemini',
    'generate-content',
    'gemini-test-model',
    'gemini-test',
    '{"queryId":"10000000-0000-0000-0000-000000000001","queryRevisionId":"10000000-0000-0000-0000-000000000011","queryText":"Qual CRM devo escolher?","target":{"provider":"gemini","surface":"generate-content","model":"gemini-test-model"},"protocol":{"id":"analysis-test","version":"1.0","webSearch":"OFF"},"locale":{"language":"pt-BR","country":"BR","timezone":"America/Sao_Paulo"}}'::jsonb,
    'COMPLETED', 1, 1, 30,
    '2026-01-01T00:00:04Z',
    '2026-01-01T00:00:04Z',
    '2026-01-01T00:00:07Z'
  ),
  (
    '10000000-0000-0000-0000-000000000033',
    '10000000-0000-0000-0000-000000000021',
    2,
    0,
    'gemini',
    'generate-content',
    'gemini-test-model',
    'gemini-test',
    '{"queryId":"10000000-0000-0000-0000-000000000001","queryRevisionId":"10000000-0000-0000-0000-000000000011","queryText":"Qual CRM devo escolher?","target":{"provider":"gemini","surface":"generate-content","model":"gemini-test-model"},"protocol":{"id":"analysis-test","version":"1.0","webSearch":"OFF"},"locale":{"language":"pt-BR","country":"BR","timezone":"America/Sao_Paulo"}}'::jsonb,
    'COMPLETED', 1, 1, 30,
    '2026-01-01T00:00:05Z',
    '2026-01-01T00:00:05Z',
    '2026-01-01T00:00:08Z'
  )
ON CONFLICT DO NOTHING;

INSERT INTO public.probe_artifacts (
  id,
  job_id,
  attempt_number,
  kind,
  body,
  byte_length,
  content_type,
  headers,
  sha256,
  sanitization_version,
  sanitized,
  hash_scope,
  created_at
) VALUES
  (
    '10000000-0000-0000-0000-000000000041',
    '10000000-0000-0000-0000-000000000031',
    1,
    'REQUEST',
    convert_to($body${"contents":[{"role":"user","parts":[{"text":"Qual CRM devo escolher?"}]}]}$body$, 'UTF8'),
    75,
    'application/json',
    '{}'::jsonb,
    '5fe52d24d2222e326cafea879afd89659ddeefc2a9323160d35ff6dd6c6f32d1',
    'test/1.0', false, 'CAPTURED_BODY',
    '2026-01-01T00:00:03Z'
  ),
  (
    '10000000-0000-0000-0000-000000000043',
    '10000000-0000-0000-0000-000000000032',
    1,
    'REQUEST',
    convert_to($body${"contents":[{"role":"user","parts":[{"text":"Qual CRM devo escolher?"}]}]}$body$, 'UTF8'),
    75,
    'application/json',
    '{}'::jsonb,
    '5fe52d24d2222e326cafea879afd89659ddeefc2a9323160d35ff6dd6c6f32d1',
    'test/1.0', false, 'CAPTURED_BODY',
    '2026-01-01T00:00:04Z'
  ),
  (
    '10000000-0000-0000-0000-000000000045',
    '10000000-0000-0000-0000-000000000033',
    1,
    'REQUEST',
    convert_to($body${"contents":[{"role":"user","parts":[{"text":"Qual CRM devo escolher?"}]}]}$body$, 'UTF8'),
    75,
    'application/json',
    '{}'::jsonb,
    '5fe52d24d2222e326cafea879afd89659ddeefc2a9323160d35ff6dd6c6f32d1',
    'test/1.0', false, 'CAPTURED_BODY',
    '2026-01-01T00:00:05Z'
  )
ON CONFLICT DO NOTHING;

INSERT INTO public.execution_attempts (
  job_id,
  attempt_number,
  reservation_token,
  request_artifact_id,
  started_at,
  adapter_version,
  engine_version,
  runtime_build,
  endpoint
) VALUES
  (
    '10000000-0000-0000-0000-000000000031', 1,
    '10000000-0000-0000-0000-000000000051',
    '10000000-0000-0000-0000-000000000041',
    '2026-01-01T00:00:03Z', 'test/1.0', 'test/1.0', 'test',
    'https://generativelanguage.googleapis.com/test'
  ),
  (
    '10000000-0000-0000-0000-000000000032', 1,
    '10000000-0000-0000-0000-000000000052',
    '10000000-0000-0000-0000-000000000043',
    '2026-01-01T00:00:04Z', 'test/1.0', 'test/1.0', 'test',
    'https://generativelanguage.googleapis.com/test'
  ),
  (
    '10000000-0000-0000-0000-000000000033', 1,
    '10000000-0000-0000-0000-000000000053',
    '10000000-0000-0000-0000-000000000045',
    '2026-01-01T00:00:05Z', 'test/1.0', 'test/1.0', 'test',
    'https://generativelanguage.googleapis.com/test'
  )
ON CONFLICT DO NOTHING;

INSERT INTO public.probe_artifacts (
  id,
  job_id,
  attempt_number,
  kind,
  body,
  byte_length,
  content_type,
  headers,
  sha256,
  sanitization_version,
  sanitized,
  hash_scope,
  created_at
) VALUES
  (
    '10000000-0000-0000-0000-000000000042',
    '10000000-0000-0000-0000-000000000031',
    1,
    'RESPONSE',
    convert_to($body${"modelVersion":"gemini-reported-model","candidates":[{"content":{"parts":[{"text":"HubSpot é popular, mas para este cenário eu escolheria Salesforce."}]}}]}$body$, 'UTF8'),
    159,
    'application/json',
    '{}'::jsonb,
    '76ecf02cdd6dea5d44f79bd8bd2a4725940e47746cf0c038fb7085c662c10af6',
    'test/1.0', false, 'CAPTURED_BODY',
    '2026-01-01T00:00:06Z'
  ),
  (
    '10000000-0000-0000-0000-000000000044',
    '10000000-0000-0000-0000-000000000032',
    1,
    'RESPONSE',
    convert_to($body${"modelVersion":"gemini-reported-model","candidates":[{"content":{"parts":[{"text":"1. HubSpot\n2. Salesforce"}]}}]}$body$, 'UTF8'),
    116,
    'application/json',
    '{}'::jsonb,
    '9dd1b26bc58f6e5e0c55548f8211159a7cf7b5b867ffb85ca57c9440c198a2e1',
    'test/1.0', false, 'CAPTURED_BODY',
    '2026-01-01T00:00:07Z'
  ),
  (
    '10000000-0000-0000-0000-000000000046',
    '10000000-0000-0000-0000-000000000033',
    1,
    'RESPONSE',
    convert_to($body${"modelVersion":"gemini-reported-model","candidates":[{"content":{"parts":[{"text":"HubSpot é fácil de usar e possui excelente integração, mas o atendimento deixa a desejar."}]}}]}$body$, 'UTF8'),
    184,
    'application/json',
    '{}'::jsonb,
    '91d8ff6642df2da4cf7dedfd01d070b01db0b78f651ff2a29f97736be2256218',
    'test/1.0', false, 'CAPTURED_BODY',
    '2026-01-01T00:00:08Z'
  )
ON CONFLICT DO NOTHING;

INSERT INTO public.probe_runs (
  id,
  job_id,
  request_id,
  attempt_number,
  outcome,
  http_status,
  started_at,
  finished_at,
  elapsed_ms,
  request_artifact_id,
  response_artifact_id,
  record,
  canonical_record,
  record_sha256,
  created_at
) VALUES
  (
    '10000000-0000-0000-0000-000000000061',
    '10000000-0000-0000-0000-000000000031',
    '10000000-0000-0000-0000-000000000021',
    1, 'RESPONSE', 200,
    '2026-01-01T00:00:03Z', '2026-01-01T00:00:06Z', 3000,
    '10000000-0000-0000-0000-000000000041',
    '10000000-0000-0000-0000-000000000042',
    '{"schema_version":"probe-run/1.0","run_id":"10000000-0000-0000-0000-000000000061","reported_model":"gemini-reported-model","snapshot":{"queryId":"10000000-0000-0000-0000-000000000001","queryRevisionId":"10000000-0000-0000-0000-000000000011","queryText":"Qual CRM devo escolher?","target":{"provider":"gemini","surface":"generate-content","model":"gemini-test-model"},"locale":{"language":"pt-BR","country":"BR","timezone":"America/Sao_Paulo"}}}'::jsonb,
    '{"fixture":"run-1"}', repeat('a', 64),
    '2026-01-01T00:00:06Z'
  ),
  (
    '10000000-0000-0000-0000-000000000062',
    '10000000-0000-0000-0000-000000000032',
    '10000000-0000-0000-0000-000000000021',
    1, 'RESPONSE', 200,
    '2026-01-01T00:00:04Z', '2026-01-01T00:00:07Z', 3000,
    '10000000-0000-0000-0000-000000000043',
    '10000000-0000-0000-0000-000000000044',
    '{"schema_version":"probe-run/1.0","run_id":"10000000-0000-0000-0000-000000000062","reported_model":"gemini-reported-model","snapshot":{"queryId":"10000000-0000-0000-0000-000000000001","queryRevisionId":"10000000-0000-0000-0000-000000000011","queryText":"Qual CRM devo escolher?","target":{"provider":"gemini","surface":"generate-content","model":"gemini-test-model"},"locale":{"language":"pt-BR","country":"BR","timezone":"America/Sao_Paulo"}}}'::jsonb,
    '{"fixture":"run-2"}', repeat('b', 64),
    '2026-01-01T00:00:07Z'
  ),
  (
    '10000000-0000-0000-0000-000000000063',
    '10000000-0000-0000-0000-000000000033',
    '10000000-0000-0000-0000-000000000021',
    1, 'RESPONSE', 200,
    '2026-01-01T00:00:05Z', '2026-01-01T00:00:08Z', 3000,
    '10000000-0000-0000-0000-000000000045',
    '10000000-0000-0000-0000-000000000046',
    '{"schema_version":"probe-run/1.0","run_id":"10000000-0000-0000-0000-000000000063","reported_model":"gemini-reported-model","snapshot":{"queryId":"10000000-0000-0000-0000-000000000001","queryRevisionId":"10000000-0000-0000-0000-000000000011","queryText":"Qual CRM devo escolher?","target":{"provider":"gemini","surface":"generate-content","model":"gemini-test-model"},"locale":{"language":"pt-BR","country":"BR","timezone":"America/Sao_Paulo"}}}'::jsonb,
    '{"fixture":"run-3"}', repeat('c', 64),
    '2026-01-01T00:00:08Z'
  )
ON CONFLICT DO NOTHING;

COMMIT;
