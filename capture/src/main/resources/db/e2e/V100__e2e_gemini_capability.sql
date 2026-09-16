-- Deterministic full-stack fixture. This location is enabled only by the E2E compose file.
INSERT INTO providers (id, active)
VALUES ('gemini', true)
ON CONFLICT (id) DO UPDATE SET active = EXCLUDED.active;

INSERT INTO surfaces (provider_id, id, active)
VALUES ('gemini', 'generate-content', true)
ON CONFLICT (provider_id, id) DO UPDATE SET active = EXCLUDED.active;

INSERT INTO models (provider_id, surface_id, id, active, web_search_supported)
VALUES ('gemini', 'generate-content', 'e2e-gemini', true, false)
ON CONFLICT (provider_id, surface_id, id) DO UPDATE
SET active = EXCLUDED.active,
    web_search_supported = EXCLUDED.web_search_supported;

INSERT INTO app.provider_model_capabilities (
  provider_id,
  surface_id,
  model_id,
  credential_profile_id,
  production_enabled,
  live_validation_status,
  validated_normalizer,
  validated_normalizer_version,
  validated_normalized_schema_version,
  live_validated_at,
  validation_reference
)
VALUES (
  'gemini',
  'generate-content',
  'e2e-gemini',
  'gemini',
  true,
  'PASSED',
  'gemini-generate-content',
  '1.0.0',
  '1.0',
  clock_timestamp(),
  'deterministic-e2e-fake-provider'
)
ON CONFLICT (provider_id, surface_id, model_id, credential_profile_id) DO UPDATE
SET production_enabled = EXCLUDED.production_enabled,
    live_validation_status = EXCLUDED.live_validation_status,
    validated_normalizer = EXCLUDED.validated_normalizer,
    validated_normalizer_version = EXCLUDED.validated_normalizer_version,
    validated_normalized_schema_version = EXCLUDED.validated_normalized_schema_version,
    live_validated_at = EXCLUDED.live_validated_at,
    validation_reference = EXCLUDED.validation_reference,
    updated_at = clock_timestamp();
