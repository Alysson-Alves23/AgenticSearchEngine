package dev.agentvisibility.provider.application;

import java.util.List;
import java.util.Optional;
import org.springframework.stereotype.Component;

@Component
public class ProviderAnalysisRegistry {
  public record Support(
      String provider,
      String surface,
      String normalizer,
      String normalizerVersion,
      String normalizedSchemaVersion,
      boolean analysisSupported,
      String defaultCredentialProfileId) {}

  private final List<Support> supports;

  public ProviderAnalysisRegistry() {
    this(
        List.of(
            new Support(
                "gemini",
                "generate-content",
                "gemini-generate-content",
                "1.0.0",
                "1.0",
                true,
                "gemini"),
            new Support(
                "openai",
                "responses-api",
                "openai-responses",
                "1.0.0",
                "1.0",
                true,
                "default")));
  }

  ProviderAnalysisRegistry(List<Support> supports) {
    this.supports = List.copyOf(supports);
  }

  public Optional<Support> find(String provider, String surface) {
    return supports.stream()
        .filter(value -> value.provider().equals(provider) && value.surface().equals(surface))
        .findFirst();
  }
}
