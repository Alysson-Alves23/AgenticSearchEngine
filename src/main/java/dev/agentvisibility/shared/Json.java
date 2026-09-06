package dev.agentvisibility.shared;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class Json {
  private final ObjectMapper mapper;

  public Json(ObjectMapper mapper) {
    this.mapper = mapper;
  }

  public String write(Object value) {
    try {
      return mapper.writeValueAsString(value);
    } catch (Exception e) {
      throw new IllegalArgumentException("Cannot serialize value", e);
    }
  }

  public <T> T read(String value, Class<T> type) {
    try {
      return mapper.readValue(value, type);
    } catch (Exception e) {
      throw new IllegalArgumentException("Cannot deserialize value", e);
    }
  }

  public JsonNode tree(String value) {
    return read(value, JsonNode.class);
  }

  public String canonical(Object value) {
    return write(sorted(mapper.valueToTree(value)));
  }

  private JsonNode sorted(JsonNode value) {
    if (value.isObject()) {
      ObjectNode result = mapper.createObjectNode();
      TreeSet<String> keys = new TreeSet<>();
      value.fieldNames().forEachRemaining(keys::add);
      keys.forEach(k -> result.set(k, sorted(value.get(k))));
      return result;
    }
    if (value.isArray()) {
      ArrayNode result = mapper.createArrayNode();
      value.forEach(v -> result.add(sorted(v)));
      return result;
    }
    return value;
  }

  public static String sha256(byte[] bytes) {
    try {
      return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    } catch (Exception e) {
      throw new IllegalStateException(e);
    }
  }

  public static String sha256(String text) {
    return sha256(text.getBytes(StandardCharsets.UTF_8));
  }
}
