package dev.agentvisibility.provider.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import dev.agentvisibility.provider.application.ProviderCapabilityRepository.LiveValidationStatus;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.CaptureSettings;
import java.net.URI;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class ProviderCapabilityServiceTest {
  private static final ExecutionTarget TARGET =
      new ExecutionTarget("gemini", "generate-content", "gemini-test", "gemini");
  private final ProviderCapabilityRepository validations =
      mock(ProviderCapabilityRepository.class);
  private final CatalogRepository catalog = mock(CatalogRepository.class);
  private final ProviderRegistry providers = mock(ProviderRegistry.class);
  private ProviderCapabilityService service;

  @BeforeEach
  void setUp() {
    service = serviceWithCredentials(Map.of("gemini", "test-secret"));
    when(providers.supports(TARGET)).thenReturn(true);
    when(catalog.availability(TARGET))
        .thenReturn(Optional.of(new CatalogRepository.TargetAvailability(true, true)));
    when(validations.find(TARGET)).thenReturn(Optional.of(passed("1.0.0")));
  }

  @Test
  void requiresEveryGateAndAcceptsMatchingLiveValidation() {
    var capability = service.evaluate(TARGET);

    assertThat(capability.captureAdapterExists()).isTrue();
    assertThat(capability.normalizerExists()).isTrue();
    assertThat(capability.analysisSupportsNormalizedContract()).isTrue();
    assertThat(capability.modelRegistered()).isTrue();
    assertThat(capability.catalogActive()).isTrue();
    assertThat(capability.credentialConfigured()).isTrue();
    assertThat(capability.productionEnabled()).isTrue();
    assertThat(capability.liveValidationPassed()).isTrue();
    assertThat(capability.webSearchSupported()).isTrue();
    assertThat(capability.operational()).isTrue();
  }

  @Test
  void staleNormalizerValidationAndMissingCredentialBlockTheTarget() {
    when(validations.find(TARGET)).thenReturn(Optional.of(passed("0.9.0")));
    assertThat(service.evaluate(TARGET).liveValidationPassed()).isFalse();

    service = serviceWithCredentials(Map.of());
    assertThat(service.evaluate(TARGET).credentialConfigured()).isFalse();
    assertThatThrownBy(() -> service.requireOperational(TARGET, "targets"))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("not operational end-to-end");
  }

  @Test
  void availableTargetsContainsOnlyFullyOperationalRows() {
    var failedTarget =
        new ExecutionTarget("gemini", "generate-content", "failed-model", "gemini");
    var failed =
        new ProviderCapabilityRepository.Validation(
            "gemini",
            "generate-content",
            "failed-model",
            "gemini",
            true,
            LiveValidationStatus.FAILED,
            "gemini-generate-content",
            "1.0.0",
            "1.0",
            Instant.parse("2026-09-11T12:00:00Z"),
            "failed-smoke");
    when(validations.findAll()).thenReturn(List.of(passed("1.0.0"), failed));
    when(providers.supports(failedTarget)).thenReturn(true);
    when(catalog.availability(failedTarget))
        .thenReturn(Optional.of(new CatalogRepository.TargetAvailability(true, true)));
    when(validations.find(failedTarget)).thenReturn(Optional.of(failed));

    assertThat(service.operationalTargets())
        .extracting(ProviderCapabilityService.Capability::model)
        .containsExactly("gemini-test");
  }

  private ProviderCapabilityService serviceWithCredentials(Map<String, String> credentials) {
    var settings =
        new CaptureSettings(
            false,
            1,
            60,
            30,
            3,
            30,
            "test",
            "test",
            URI.create("http://127.0.0.1:1"),
            URI.create("http://127.0.0.1:1"),
            credentials);
    return new ProviderCapabilityService(
        validations, new ProviderAnalysisRegistry(), catalog, providers, settings);
  }

  private static ProviderCapabilityRepository.Validation passed(String normalizerVersion) {
    return new ProviderCapabilityRepository.Validation(
        "gemini",
        "generate-content",
        "gemini-test",
        "gemini",
        true,
        LiveValidationStatus.PASSED,
        "gemini-generate-content",
        normalizerVersion,
        "1.0",
        Instant.parse("2026-09-11T12:00:00Z"),
        "live-smoke");
  }
}
