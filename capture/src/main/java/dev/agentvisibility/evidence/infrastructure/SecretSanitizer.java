package dev.agentvisibility.evidence.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import dev.agentvisibility.evidence.application.ArtifactSanitizer;
import dev.agentvisibility.shared.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.*;
import org.springframework.stereotype.Component;

/** Preserves original bytes unless sanitization is required; altered content is marked. */
@Component
public class SecretSanitizer implements ArtifactSanitizer {
  private static final Set<String> SAFE_HEADERS =
      Set.of("content-type", "x-request-id", "retry-after", "openai-processing-ms");
  private static final Pattern SENSITIVE_KEY =
      Pattern.compile(
          "(?i)(authorization|proxy-authorization|cookie|set-cookie|x-goog-api-key|api[-_]?key|access[-_]?token|refresh[-_]?token|password|secret)");
  private static final Pattern BEARER = Pattern.compile("(?i)Bearer\\s+[A-Za-z0-9._~+/-]+=*");
  private final Json json;
  private final CaptureSettings settings;

  public SecretSanitizer(Json json, CaptureSettings settings) {
    this.json = json;
    this.settings = settings;
  }

  public Sanitized sanitize(byte[] body, Map<String, String> headers) {
    String raw = new String(body, StandardCharsets.UTF_8), clean = redactKnown(raw);
    // Re-serialize only when a structured secret field actually requires removal.
    try {
      JsonNode tree = json.tree(clean);
      if (tree.isTextual() && !tree.asText().equals(redactKnown(tree.asText())))
        clean = json.write(redactKnown(tree.asText()));
      else if (redactFields(tree)) clean = json.write(tree);
    } catch (IllegalArgumentException ignored) {
      clean =
          clean.replaceAll(
              "(?i)(api[-_]?key|password|secret|access[-_]?token)([\\\"'\\s:=]+)([^\\s\\\"'<>,&}]+)",
              "$1$2[REDACTED]");
    }
    Map<String, String> safe = new TreeMap<>();
    headers.forEach(
        (k, v) -> {
          if (SAFE_HEADERS.contains(k.toLowerCase(Locale.ROOT)))
            safe.put(k.toLowerCase(Locale.ROOT), redactKnown(v));
        });
    byte[] result = raw.equals(clean) ? body : clean.getBytes(StandardCharsets.UTF_8);
    boolean changed =
        !Arrays.equals(result, body) || headers.size() != safe.size() || !headers.equals(safe);
    return new Sanitized(
        result, Map.copyOf(safe), changed, !Arrays.equals(result, body), "secrets/1.1");
  }

  private String redactKnown(String text) {
    String result = BEARER.matcher(text).replaceAll("Bearer [REDACTED]");
    if (settings.credentials() != null)
      for (String secret : settings.credentials().values()) {
        if (secret != null && !secret.isBlank()) {
          result = result.replace(secret, "[REDACTED]");
          String escaped = json.write(secret);
          result = result.replace(escaped.substring(1, escaped.length() - 1), "[REDACTED]");
        }
      }
    return result;
  }

  private boolean redactFields(JsonNode node) {
    boolean changed = false;
    if (node.isObject()) {
      var object = (com.fasterxml.jackson.databind.node.ObjectNode) node;
      List<String> fields = new ArrayList<>();
      node.fieldNames().forEachRemaining(fields::add);
      for (String field : fields) {
        if (SENSITIVE_KEY.matcher(field).matches()) {
          object.put(field, "[REDACTED]");
          changed = true;
        } else if (node.get(field).isTextual()) {
          String original = node.get(field).asText();
          String safe = redactKnown(original);
          if (!original.equals(safe)) {
            object.put(field, safe);
            changed = true;
          }
        } else changed |= redactFields(node.get(field));
        String safeName = redactKnown(field);
        if (!field.equals(safeName)) {
          object.set(safeName, object.remove(field));
          changed = true;
        }
      }
    } else if (node.isArray()) {
      var array = (com.fasterxml.jackson.databind.node.ArrayNode) node;
      for (int i = 0; i < array.size(); i++) {
        JsonNode child = array.get(i);
        if (child.isTextual()) {
          String original = child.asText(), safe = redactKnown(original);
          if (!original.equals(safe)) {
            array.set(i, com.fasterxml.jackson.databind.node.TextNode.valueOf(safe));
            changed = true;
          }
        } else changed |= redactFields(child);
      }
    }
    return changed;
  }
}
