package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.yaml.snakeyaml.Yaml;

class OpenApiTest {
  @Test
  void specificationParsesAndAllLocalReferencesResolve() throws Exception {
    Map<String, Object> document;
    try (var resource = getClass().getResourceAsStream("/static/openapi.yaml")) {
      assertThat(resource).as("Packaged shared OpenAPI contract").isNotNull();
      document = new Yaml().load(resource);
    }
    assertThat(document.get("openapi")).isEqualTo("3.0.3");
    inspect(document, document);
    var paths = (Map<?, ?>) document.get("paths");
    assertThat(paths.size()).isEqualTo(30);
    assertThat(paths.containsKey("/api/v1/workspaces/{workspaceId}/available-targets")).isTrue();
  }

  private void inspect(Object value, Map<String, Object> root) {
    if (value instanceof Map<?, ?> map) {
      if (map.containsKey("$ref")) {
        String ref = (String) map.get("$ref");
        Object target = root;
        for (String part : ref.substring(2).split("/")) target = ((Map<?, ?>) target).get(part);
        assertThat(target).as(ref).isNotNull();
      }
      map.values().forEach(child -> inspect(child, root));
    } else if (value instanceof List<?> list) list.forEach(child -> inspect(child, root));
  }
}
