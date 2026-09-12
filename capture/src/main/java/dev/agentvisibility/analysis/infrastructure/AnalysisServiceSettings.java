package dev.agentvisibility.analysis.infrastructure;

import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import java.net.URI;
import java.time.Duration;
import java.util.Set;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("analysis.service")
public record AnalysisServiceSettings(
    boolean enabled,
    @NotNull URI url,
    String internalToken,
    @NotNull Duration connectTimeout,
    @NotNull Duration requestTimeout,
    @Min(1) @Max(5) int getMaxAttempts,
    @NotNull Duration getRetryBackoff) {

  @AssertTrue(message = "ANALYSIS_INTERNAL_TOKEN is required when the analysis client is enabled")
  public boolean isTokenConfigured() {
    return !enabled || (internalToken != null && !internalToken.isBlank());
  }

  @AssertTrue(
      message =
          "Analysis service URL must use HTTPS or private/loopback HTTP, without credentials, query or fragment")
  public boolean isUrlSafe() {
    if (url == null || url.getHost() == null) return false;
    boolean http = "http".equalsIgnoreCase(url.getScheme());
    boolean https = "https".equalsIgnoreCase(url.getScheme());
    boolean privateHttpHost =
        Set.of("127.0.0.1", "localhost", "::1", "analysis-api").contains(url.getHost());
    return (https || (http && privateHttpHost))
        && url.getUserInfo() == null
        && url.getQuery() == null
        && url.getFragment() == null;
  }

  @AssertTrue(message = "Analysis service timeouts and retry backoff must be positive")
  public boolean areDurationsValid() {
    return connectTimeout != null
        && !connectTimeout.isNegative()
        && !connectTimeout.isZero()
        && requestTimeout != null
        && !requestTimeout.isNegative()
        && !requestTimeout.isZero()
        && getRetryBackoff != null
        && !getRetryBackoff.isNegative();
  }

  @Override
  public String toString() {
    return "AnalysisServiceSettings[enabled="
        + enabled
        + ", url="
        + url
        + ", internalToken=<redacted>, connectTimeout="
        + connectTimeout
        + ", requestTimeout="
        + requestTimeout
        + ", getMaxAttempts="
        + getMaxAttempts
        + ", getRetryBackoff="
        + getRetryBackoff
        + "]";
  }
}
