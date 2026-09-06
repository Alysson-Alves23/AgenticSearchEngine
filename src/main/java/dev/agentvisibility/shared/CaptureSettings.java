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
    Map<String, String> credentials) {
  public String credential(String profile) {
    return credentials == null ? null : credentials.get(profile);
  }

  @AssertTrue(
      message =
          "Provider endpoint must use HTTPS (or loopback HTTP for tests), without userinfo, query"
              + " or fragment")
  public boolean isEndpointSafe() {
    if (openaiEndpoint == null || openaiEndpoint.getHost() == null) return false;
    boolean local =
        java.util.Set.of("127.0.0.1", "localhost", "[::1]").contains(openaiEndpoint.getHost());
    return ("https".equals(openaiEndpoint.getScheme())
            || (local && "http".equals(openaiEndpoint.getScheme())))
        && openaiEndpoint.getUserInfo() == null
        && openaiEndpoint.getQuery() == null
        && openaiEndpoint.getFragment() == null;
  }
}
