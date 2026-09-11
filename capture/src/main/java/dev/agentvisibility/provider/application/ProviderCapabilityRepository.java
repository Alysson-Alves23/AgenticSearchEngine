package dev.agentvisibility.provider.application;

import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.time.Instant;
import java.util.List;
import java.util.Optional;

public interface ProviderCapabilityRepository {
  enum LiveValidationStatus {
    NOT_RUN,
    PASSED,
    FAILED
  }

  record Validation(
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      boolean productionEnabled,
      LiveValidationStatus liveValidationStatus,
      String validatedNormalizer,
      String validatedNormalizerVersion,
      String validatedNormalizedSchemaVersion,
      Instant liveValidatedAt,
      String validationReference) {}

  Optional<Validation> find(ExecutionTarget target);

  List<Validation> findAll();

  void save(Validation validation);
}
