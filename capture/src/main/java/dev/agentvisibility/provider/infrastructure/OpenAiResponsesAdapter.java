package dev.agentvisibility.provider.infrastructure;

import dev.agentvisibility.probe.domain.ProbeSpecification.*;
import dev.agentvisibility.provider.application.ProviderAdapter;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class OpenAiResponsesAdapter implements ProviderAdapter {
  private final Json json;
  private final CaptureSettings settings;

  public OpenAiResponsesAdapter(Json json, CaptureSettings settings) {
    this.json = json;
    this.settings = settings;
  }

  public boolean supports(ExecutionTarget target) {
    return target != null
        && "openai".equals(target.provider())
        && "responses-api".equals(target.surface());
  }

  public PreparedRequest prepare(Snapshot snapshot) {
    Map<String, Object> body = new LinkedHashMap<>();
    body.put("model", snapshot.target().model());
    body.put("input", snapshot.queryText());
    body.put("store", false);
    body.put("stream", false);
    if (snapshot.protocol().instructions() != null && !snapshot.protocol().instructions().isBlank())
      body.put("instructions", snapshot.protocol().instructions());
    if (snapshot.protocol().maxOutputTokens() != null)
      body.put("max_output_tokens", snapshot.protocol().maxOutputTokens());
    if (snapshot.protocol().webSearch() != SearchMode.OFF) {
      Map<String, Object> location = new LinkedHashMap<>();
      location.put("type", "approximate");
      location.put("country", snapshot.locale().country());
      location.put("timezone", snapshot.locale().timezone());
      if (snapshot.locale().city() != null) location.put("city", snapshot.locale().city());
      if (snapshot.locale().region() != null) location.put("region", snapshot.locale().region());
      body.put("tools", List.of(Map.of("type", "web_search", "user_location", location)));
      body.put(
          "tool_choice",
          snapshot.protocol().webSearch() == SearchMode.REQUIRED ? "required" : "auto");
      body.put("include", List.of("web_search_call.action.sources"));
    }
    return new PreparedRequest(
        settings.openaiEndpoint(),
        json.write(body).getBytes(StandardCharsets.UTF_8),
        Map.of("content-type", "application/json"),
        "openai-responses/1.0",
        Authentication.BEARER);
  }

  public ResponseMetadata inspect(byte[] body, Map<String, String> headers) {
    try {
      var node = json.tree(new String(body, StandardCharsets.UTF_8));
      boolean valid =
          node.isObject()
              && node.path("id").isTextual()
              && !node.path("id").asText().isBlank()
              && node.path("status").isTextual()
              && (!"completed".equals(node.path("status").asText())
                  || node.path("output").isArray());
      return new ResponseMetadata(
          node.path("model").asText(null),
          node.path("status").asText(null),
          headers.get("x-request-id"),
          node.hasNonNull("usage") ? json.write(node.get("usage")) : null,
          valid,
          valid && "completed".equals(node.path("status").asText()));
    } catch (IllegalArgumentException e) {
      return new ResponseMetadata(null, null, headers.get("x-request-id"), null, false, false);
    }
  }
}
