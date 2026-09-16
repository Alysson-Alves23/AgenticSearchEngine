package dev.agentvisibility.provider.infrastructure;

import dev.agentvisibility.provider.application.ProviderCapabilityRepository;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcProviderCapabilityRepository implements ProviderCapabilityRepository {
  private final JdbcTemplate jdbc;

  public JdbcProviderCapabilityRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  @Override
  public Optional<Validation> find(ExecutionTarget target) {
    return jdbc
        .query(
            """
            SELECT *
            FROM app.provider_model_capabilities
            WHERE provider_id = ? AND surface_id = ? AND model_id = ?
              AND credential_profile_id = ?
            """,
            (result, row) -> validation(result),
            target.provider(),
            target.surface(),
            target.model(),
            target.credentialProfileId())
        .stream()
        .findFirst();
  }

  @Override
  public List<Validation> findAll() {
    return jdbc.query(
        """
        SELECT *
        FROM app.provider_model_capabilities
        ORDER BY provider_id, surface_id, model_id, credential_profile_id
        """,
        (result, row) -> validation(result));
  }

  @Override
  public void save(Validation value) {
    jdbc.update(
        """
        INSERT INTO app.provider_model_capabilities (
          provider_id, surface_id, model_id, credential_profile_id,
          production_enabled, live_validation_status, validated_normalizer,
          validated_normalizer_version, validated_normalized_schema_version,
          live_validated_at, validation_reference
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (provider_id, surface_id, model_id, credential_profile_id)
        DO UPDATE SET
          production_enabled = excluded.production_enabled,
          live_validation_status = excluded.live_validation_status,
          validated_normalizer = excluded.validated_normalizer,
          validated_normalizer_version = excluded.validated_normalizer_version,
          validated_normalized_schema_version = excluded.validated_normalized_schema_version,
          live_validated_at = excluded.live_validated_at,
          validation_reference = excluded.validation_reference,
          updated_at = clock_timestamp()
        """,
        value.provider(),
        value.surface(),
        value.model(),
        value.credentialProfileId(),
        value.productionEnabled(),
        value.liveValidationStatus().name(),
        value.validatedNormalizer(),
        value.validatedNormalizerVersion(),
        value.validatedNormalizedSchemaVersion(),
        value.liveValidatedAt() == null ? null : Timestamp.from(value.liveValidatedAt()),
        value.validationReference());
  }

  private static Validation validation(ResultSet result) throws SQLException {
    var validatedAt = result.getTimestamp("live_validated_at");
    return new Validation(
        result.getString("provider_id"),
        result.getString("surface_id"),
        result.getString("model_id"),
        result.getString("credential_profile_id"),
        result.getBoolean("production_enabled"),
        LiveValidationStatus.valueOf(result.getString("live_validation_status")),
        result.getString("validated_normalizer"),
        result.getString("validated_normalizer_version"),
        result.getString("validated_normalized_schema_version"),
        validatedAt == null ? null : validatedAt.toInstant(),
        result.getString("validation_reference"));
  }
}
