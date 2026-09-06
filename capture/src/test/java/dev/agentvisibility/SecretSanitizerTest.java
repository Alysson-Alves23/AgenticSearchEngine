package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import dev.agentvisibility.evidence.infrastructure.SecretSanitizer;
import dev.agentvisibility.shared.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.junit.jupiter.api.Test;

class SecretSanitizerTest {
  private final Json json = new Json(new ObjectMapper());
  private final SecretSanitizer sanitizer =
      new SecretSanitizer(
          json,
          new CaptureSettings(
              false,
              2,
              10,
              120,
              3,
              45,
              "test",
              "test",
              URI.create("https://api.openai.com/v1/responses"),
              URI.create("https://generativelanguage.googleapis.com/v1beta/models"),
              Map.of("default", "token-test")));

  @Test
  void preservesNonSensitiveUtf8BytesIncludingWhitespaceAndUnicode() {
    byte[] original =
        "{ \"text\" : \"ação café 😀\", \"usage\": {\"input_tokens\":1} }"
            .getBytes(StandardCharsets.UTF_8);
    var safe = sanitizer.sanitize(original, Map.of("content-type", "application/json"));
    assertThat(safe.body()).isEqualTo(original);
    assertThat(safe.bodyChanged()).isFalse();
  }

  @Test
  void removesSecretsAfterJsonUnescapingIncludingNestedArraysAndKeys() {
    String escaped = "\\" + "u0074oken-test";
    byte[] original =
        ("{\"output\":[\""
                + escaped
                + "\",{\"text\":\""
                + escaped
                + "\"}],\""
                + escaped
                + "\":\"value\",\"access_token\":\"unknown-secret\"}")
            .getBytes(StandardCharsets.UTF_8);
    var safe = sanitizer.sanitize(original, Map.of());
    assertThat(safe.bodyChanged()).isTrue();
    assertThat(json.tree(new String(safe.body(), StandardCharsets.UTF_8)).toString())
        .doesNotContain("token-test", "unknown-secret")
        .contains("[REDACTED]");
  }

  @Test
  void droppingSensitiveHeadersDoesNotChangeBodyHashScope() {
    var safe =
        sanitizer.sanitize(
            "{}".getBytes(StandardCharsets.UTF_8),
            Map.of(
                "authorization",
                "Bearer token-test",
                "set-cookie",
                "private=1",
                "x-request-id",
                "req-1"));
    assertThat(safe.changed()).isTrue();
    assertThat(safe.bodyChanged()).isFalse();
    assertThat(safe.headers()).containsOnlyKeys("x-request-id");
  }
}
