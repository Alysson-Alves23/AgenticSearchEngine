CREATE TABLE app.provider_model_capabilities (
  provider_id text NOT NULL,
  surface_id text NOT NULL,
  model_id text NOT NULL,
  credential_profile_id text NOT NULL CHECK (btrim(credential_profile_id) <> ''),
  production_enabled boolean NOT NULL DEFAULT false,
  live_validation_status text NOT NULL DEFAULT 'NOT_RUN' CHECK (
    live_validation_status IN ('NOT_RUN', 'PASSED', 'FAILED')
  ),
  validated_normalizer text,
  validated_normalizer_version text,
  validated_normalized_schema_version text,
  live_validated_at timestamptz,
  validation_reference text,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (provider_id, surface_id, model_id, credential_profile_id),
  FOREIGN KEY (provider_id, surface_id, model_id)
    REFERENCES public.models(provider_id, surface_id, id),
  CHECK (
    (
      live_validation_status = 'NOT_RUN'
      AND validated_normalizer IS NULL
      AND validated_normalizer_version IS NULL
      AND validated_normalized_schema_version IS NULL
      AND live_validated_at IS NULL
      AND validation_reference IS NULL
    )
    OR (
      live_validation_status IN ('PASSED', 'FAILED')
      AND btrim(validated_normalizer) <> ''
      AND btrim(validated_normalizer_version) <> ''
      AND btrim(validated_normalized_schema_version) <> ''
      AND live_validated_at IS NOT NULL
      AND btrim(validation_reference) <> ''
    )
  )
);

CREATE INDEX provider_model_capabilities_operational_candidates
  ON app.provider_model_capabilities(
    production_enabled,
    live_validation_status,
    provider_id,
    surface_id,
    model_id
  )
  WHERE production_enabled AND live_validation_status = 'PASSED';
