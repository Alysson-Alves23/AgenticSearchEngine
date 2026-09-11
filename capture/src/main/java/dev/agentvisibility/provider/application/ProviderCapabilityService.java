package dev.agentvisibility.provider.application;

import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.CaptureSettings;
import java.util.List;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ProviderCapabilityService {
  public record Capability(
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      boolean captureAdapterExists,
      boolean normalizerExists,
      boolean analysisSupportsNormalizedContract,
      boolean modelRegistered,
      boolean catalogActive,
      boolean credentialConfigured,
      boolean productionEnabled,
      boolean liveValidationPassed,
      boolean webSearchSupported,
      String normalizer,
      String normalizerVersion,
      String normalizedSchemaVersion,
      boolean operational) {}

  private final ProviderCapabilityRepository validations;
  private final ProviderAnalysisRegistry analysis;
  private final CatalogRepository catalog;
  private final ProviderRegistry providers;
  private final CaptureSettings settings;

  public ProviderCapabilityService(
      ProviderCapabilityRepository validations,
      ProviderAnalysisRegistry analysis,
      CatalogRepository catalog,
      ProviderRegistry providers,
      CaptureSettings settings) {
    this.validations = validations;
    this.analysis = analysis;
    this.catalog = catalog;
    this.providers = providers;
    this.settings = settings;
  }

  @Transactional(readOnly = true)
  public Capability evaluate(ExecutionTarget target) {
    var declaredSupport = analysis.find(target.provider(), target.surface());
    var availability = catalog.availability(target);
    var validation = validations.find(target);

    boolean adapterExists = providers.supports(target);
    boolean normalizerExists = declaredSupport.isPresent();
    boolean analysisSupported =
        declaredSupport.map(ProviderAnalysisRegistry.Support::analysisSupported).orElse(false);
    boolean modelRegistered = availability.isPresent();
    boolean catalogActive = availability.map(CatalogRepository.TargetAvailability::active).orElse(false);
    boolean credentialConfigured = configured(settings.credential(target.credentialProfileId()));
    boolean productionEnabled =
        validation.map(ProviderCapabilityRepository.Validation::productionEnabled).orElse(false);
    boolean liveValidationPassed =
        declaredSupport.isPresent()
            && validation
                .filter(
                    value ->
                        value.liveValidationStatus()
                                == ProviderCapabilityRepository.LiveValidationStatus.PASSED
                            && value.validatedNormalizer().equals(declaredSupport.get().normalizer())
                            && value
                                .validatedNormalizerVersion()
                                .equals(declaredSupport.get().normalizerVersion())
                            && value
                                .validatedNormalizedSchemaVersion()
                                .equals(declaredSupport.get().normalizedSchemaVersion()))
                .isPresent();
    boolean operational =
        adapterExists
            && normalizerExists
            && analysisSupported
            && modelRegistered
            && catalogActive
            && credentialConfigured
            && productionEnabled
            && liveValidationPassed;

    return new Capability(
        target.provider(),
        target.surface(),
        target.model(),
        target.credentialProfileId(),
        adapterExists,
        normalizerExists,
        analysisSupported,
        modelRegistered,
        catalogActive,
        credentialConfigured,
        productionEnabled,
        liveValidationPassed,
        availability
            .map(CatalogRepository.TargetAvailability::webSearchSupported)
            .orElse(false),
        declaredSupport.map(ProviderAnalysisRegistry.Support::normalizer).orElse(null),
        declaredSupport.map(ProviderAnalysisRegistry.Support::normalizerVersion).orElse(null),
        declaredSupport.map(ProviderAnalysisRegistry.Support::normalizedSchemaVersion).orElse(null),
        operational);
  }

  @Transactional(readOnly = true)
  public List<Capability> operationalTargets() {
    return validations.findAll().stream()
        .map(
            value ->
                evaluate(
                    new ExecutionTarget(
                        value.provider(),
                        value.surface(),
                        value.model(),
                        value.credentialProfileId())))
        .filter(Capability::operational)
        .toList();
  }

  @Transactional(readOnly = true)
  public Capability requireOperational(ExecutionTarget target, String field) {
    Capability capability = evaluate(target);
    if (!capability.operational()) {
      throw ApiException.invalid(field, "Target is not operational end-to-end");
    }
    return capability;
  }

  private static boolean configured(String value) {
    return value != null && !value.isBlank();
  }
}
