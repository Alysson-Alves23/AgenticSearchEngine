package dev.agentvisibility.probe.domain;

import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.util.*;

public record ProbeSpecification(
    UUID queryRevisionId,
    List<ExecutionTarget> targets,
    int repetitions,
    Protocol protocol,
    LocaleContext locale) {
  public ProbeSpecification {
    targets = targets == null ? null : List.copyOf(targets);
  }

  public enum SearchMode {
    OFF,
    AUTO,
    REQUIRED
  }

  public record Protocol(
      String id,
      String version,
      String instructions,
      SearchMode webSearch,
      Integer maxOutputTokens) {
    public Protocol {
      if (webSearch == null) webSearch = SearchMode.AUTO;
    }
  }

  public record LocaleContext(
      String language, String country, String timezone, String city, String region) {}

  public record Snapshot(
      UUID queryId,
      UUID queryRevisionId,
      String queryText,
      ExecutionTarget target,
      Protocol protocol,
      LocaleContext locale) {}
}
