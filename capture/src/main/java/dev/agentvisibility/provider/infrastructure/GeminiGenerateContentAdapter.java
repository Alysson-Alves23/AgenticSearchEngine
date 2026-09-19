package dev.agentvisibility.provider.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import dev.agentvisibility.probe.domain.ProbeSpecification.*;
import dev.agentvisibility.provider.application.ProviderAdapter;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.stereotype.Component;

/** Translates a single, stateless probe to the Gemini Developer API. */
@Component
public class GeminiGenerateContentAdapter implements ProviderAdapter {
  private final Json json;
  private final CaptureSettings settings;

  public GeminiGenerateContentAdapter(Json json, CaptureSettings settings) {
    this.json = json;
    this.settings = settings;
  }

  @Override
  public boolean supports(ExecutionTarget target) {
    return target != null
        && "gemini".equals(target.provider())
        && "generate-content".equals(target.surface());
  }

  @Override
  public void validate(ExecutionTarget target, Protocol protocol) {
    // Model is a path segment: never allow it to change the configured endpoint or action.
    if (target.model() == null || !target.model().matches("[a-zA-Z0-9][a-zA-Z0-9._-]{0,199}"))
      throw ApiException.invalid(
          "targets.model", "Use the Gemini model ID without models/ or a URL");
    if (protocol.webSearch() == SearchMode.REQUIRED)
      throw ApiException.invalid(
          "protocol.webSearch",
          "Gemini adapter supports OFF and AUTO; REQUIRED search is not supported");
  }

  @Override
  public PreparedRequest prepare(Snapshot snapshot) {
    validate(snapshot.target(), snapshot.protocol());
    Map<String, Object> body = new LinkedHashMap<>();
    body.put(
        "contents",
        List.of(Map.of("role", "user", "parts", List.of(Map.of("text", snapshot.queryText())))));
    body.put("store", false);
    body.put(
        "generationConfig",
        snapshot.protocol().maxOutputTokens() == null
            ? Map.of("candidateCount", 1)
            : Map.of(
                "candidateCount", 1, "maxOutputTokens", snapshot.protocol().maxOutputTokens()));
    String instructions = snapshot.protocol().instructions();
    if (instructions != null && !instructions.isBlank())
      body.put("systemInstruction", Map.of("parts", List.of(Map.of("text", instructions))));
    if (snapshot.protocol().webSearch() == SearchMode.AUTO)
      body.put("tools", List.of(Map.of("google_search", Map.of())));
    String base = settings.geminiEndpoint().toString().replaceAll("/+$", "");
    return new PreparedRequest(
        URI.create(base + "/" + snapshot.target().model() + ":generateContent"),
        json.write(body).getBytes(StandardCharsets.UTF_8),
        Map.of("content-type", "application/json"),
        "gemini-generate-content/1.0",
        Authentication.GOOGLE_API_KEY);
  }

  @Override
  public ResponseMetadata inspect(byte[] body, Map<String, String> headers) {
    try {
      JsonNode root = json.tree(new String(body, StandardCharsets.UTF_8));
      JsonNode candidates = root.path("candidates");
      String status = null;
      boolean valid = false;
      if (root.isObject() && !root.has("error")) {
        if (candidates.isArray() && candidates.size() == 1) {
          status = text(candidates.get(0).path("finishReason"));
          valid = status != null && !"FINISH_REASON_UNSPECIFIED".equals(status);
          if ("STOP".equals(status))
            valid =
                candidates.get(0).path("content").path("parts").isArray()
                    && !candidates.get(0).path("content").path("parts").isEmpty();
        } else if (candidates.isMissingNode() || (candidates.isArray() && candidates.isEmpty())) {
          status = text(root.path("promptFeedback").path("blockReason"));
          valid = status != null && !"BLOCK_REASON_UNSPECIFIED".equals(status);
        }
      }
      return new ResponseMetadata(
          text(root.path("modelVersion")),
          status,
          text(root.path("responseId")),
          root.path("usageMetadata").isObject() ? json.write(root.get("usageMetadata")) : null,
          valid,
          valid && "STOP".equals(status));
    } catch (IllegalArgumentException e) {
      return new ResponseMetadata(null, null, null, null, false, false);
    }
  }

  private String text(JsonNode node) {
    return node.isTextual() && !node.asText().isBlank() ? node.asText() : null;
  }
}
