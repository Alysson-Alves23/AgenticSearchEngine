package dev.agentvisibility.evidence.application;

import java.util.Map;

public interface ArtifactSanitizer {
  record Sanitized(
      byte[] body,
      Map<String, String> headers,
      boolean changed,
      boolean bodyChanged,
      String version) {}

  Sanitized sanitize(byte[] body, Map<String, String> headers);
}
