package dev.agentvisibility.workflow.domain;

import java.time.Instant;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

public record ExecutionConfiguration(
    String schemaVersion,
    UUID organizationId,
    UUID workspaceId,
    List<EntitySnapshot> entities,
    List<QuerySnapshot> queries,
    List<TargetSnapshot> targets,
    List<ProtocolVariantSnapshot> protocolVariants,
    int repetitions,
    LocaleSnapshot locale,
    AnalysisProfile analysisProfile,
    Instant createdAt) {
  public ExecutionConfiguration {
    entities = List.copyOf(entities);
    queries = List.copyOf(queries);
    targets = List.copyOf(targets);
    protocolVariants = List.copyOf(protocolVariants);
  }

  public record EntitySnapshot(
      UUID entityId,
      String canonicalName,
      String role,
      List<String> aliases,
      List<String> domains) {
    public EntitySnapshot {
      aliases = List.copyOf(aliases);
      domains = List.copyOf(domains);
    }
  }

  public record QuerySnapshot(
      UUID workspaceQueryId,
      UUID queryId,
      UUID queryRevisionId,
      int revision,
      String queryText,
      String label) {}

  public record TargetSnapshot(
      UUID targetId,
      String provider,
      String surface,
      String requestedModel,
      String credentialProfileId,
      Map<String, Object> options) {
    public TargetSnapshot {
      options = Collections.unmodifiableMap(new LinkedHashMap<>(options));
    }
  }

  public record ProtocolVariantSnapshot(
      UUID protocolVariantId,
      String protocolKey,
      String version,
      String instructions,
      String webSearch,
      int maxOutputTokens) {}

  public record LocaleSnapshot(
      String language, String country, String timezone, String city, String region) {}

  public record AnalysisProfile(String schemaVersion, List<String> analyzers) {
    public AnalysisProfile {
      analyzers = analyzers == null ? null : List.copyOf(analyzers);
    }
  }
}
