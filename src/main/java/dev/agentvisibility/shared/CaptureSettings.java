package dev.agentvisibility.shared;

import jakarta.validation.constraints.*;
import java.net.URI;
import java.util.Map;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("capture")
public record CaptureSettings(
    boolean workerEnabled,
    @Min(1) @Max(64) int concurrency,
    @Min(1) int startsPerMinute,
    @Min(1) int timeoutSeconds,
    @Min(1) @Max(10) int maxAttempts,
    @Min(10) int leaseSeconds,
    @NotBlank String engineVersion,
    @NotBlank String runtimeBuild,
    @NotNull URI openaiEndpoint,
    @NotNull URI geminiEndpoint,
    Map<String, String> credentials) {
  public String credential(String profile) {
    return credentials == null ? null : credentials.get(profile);
  }

  @AssertTrue(
      message =
          "Provider endpoint must use HTTPS (or loopback HTTP for tests), without userinfo, query"
              + " or fragment")
  public boolean isEndpointSafe() {
    return isSafe(openaiEndpoint) && isSafe(geminiEndpoint);
  }

  private boolean isSafe(URI endpoint) {
    if (endpoint == null || endpoint.getHost() == null) return false;
    boolean local =
        java.util.Set.of("127.0.0.1", "localhost", "[::1]").contains(endpoint.getHost());
    return ("https".equals(endpoint.getScheme())
            || (local && "http".equals(endpoint.getScheme())))
        && endpoint.getUserInfo() == null
        && endpoint.getQuery() == null
        && endpoint.getFragment() == null;
  }
}
