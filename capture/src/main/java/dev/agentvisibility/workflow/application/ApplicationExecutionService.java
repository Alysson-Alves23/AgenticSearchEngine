package dev.agentvisibility.workflow.application;

import dev.agentvisibility.identity.domain.OrganizationRole;
import dev.agentvisibility.probe.domain.ProbeSpecification;
import dev.agentvisibility.provider.application.ProviderCapabilityService;
import dev.agentvisibility.provider.application.ProviderRegistry;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.Ids;
import dev.agentvisibility.shared.Json;
import dev.agentvisibility.workflow.domain.ApplicationExecution;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.AnalysisProfile;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.EntitySnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.LocaleSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.ProtocolVariantSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.QuerySnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.TargetSnapshot;
import dev.agentvisibility.workspace.application.WorkspaceRepository;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ApplicationExecutionService {
  public static final String CONFIGURATION_SCHEMA_VERSION = "application-execution/1.0";
  private static final int MAX_LOGICAL_SAMPLES = 1000;
  private static final Set<String> SUPPORTED_ANALYZERS =
      Set.of(
          "entity_mention",
          "recommendation",
          "perception",
          "ranking",
          "citation_attribution");

  public record CreateRequest(
      List<UUID> workspaceQueryIds,
      List<UUID> targetIds,
      List<UUID> protocolVariantIds,
      int repetitions,
      LocaleSnapshot locale,
      AnalysisProfile analysisProfile) {
    public CreateRequest {
      workspaceQueryIds = workspaceQueryIds == null ? null : List.copyOf(workspaceQueryIds);
      targetIds = targetIds == null ? null : List.copyOf(targetIds);
      protocolVariantIds =
          protocolVariantIds == null ? null : List.copyOf(protocolVariantIds);
    }
  }

  private final WorkspaceRepository workspaces;
  private final ApplicationExecutionRepository executions;
  private final ProviderCapabilityService capabilities;
  private final ProviderRegistry providers;
  private final Json json;
  private final Clock clock;

  @Autowired
  public ApplicationExecutionService(
      WorkspaceRepository workspaces,
      ApplicationExecutionRepository executions,
      ProviderCapabilityService capabilities,
      ProviderRegistry providers,
      Json json) {
    this(workspaces, executions, capabilities, providers, json, Clock.systemUTC());
  }

  ApplicationExecutionService(
      WorkspaceRepository workspaces,
      ApplicationExecutionRepository executions,
      ProviderCapabilityService capabilities,
      ProviderRegistry providers,
      Json json,
      Clock clock) {
    this.workspaces = workspaces;
    this.executions = executions;
    this.capabilities = capabilities;
    this.providers = providers;
    this.json = json;
    this.clock = clock;
  }

  @Transactional
  public ApplicationExecution create(
      UUID userId, UUID workspaceId, String idempotencyKey, CreateRequest request) {
    String key = required(idempotencyKey, "Idempotency-Key", 200);
    validateRequest(request);
    WorkspaceRepository.WorkspaceAccess access =
        workspaces
            .access(userId, workspaceId, true)
            .orElseThrow(() -> ApiException.missing("workspaceId"));
    requireWriter(access.role());

    String requestCanonical = json.canonical(request);
    String requestSha256 = Json.sha256(requestCanonical);
    executions.lockIdempotencyKey(workspaceId, key);
    var existing = executions.existing(workspaceId, key);
    if (existing.isPresent()) {
      if (!existing.get().requestSha256().equals(requestSha256)) {
        throw new ApiException(
            409, "Idempotency-Key", "Key already used with different execution content");
      }
      return existing.get();
    }

    List<WorkspaceRepository.Entity> entities = workspaces.entities(workspaceId);
    long owned =
        entities.stream().filter(entity -> entity.role() == WorkspaceEntityRole.OWNED).count();
    if (owned != 1) {
      throw ApiException.invalid("entities", "Exactly one active owned entity is required");
    }
    List<WorkspaceRepository.WorkspaceQuery> queries =
        selected(
            request.workspaceQueryIds(),
            workspaces.queries(workspaceId),
            WorkspaceRepository.WorkspaceQuery::id,
            "workspaceQueryIds");
    List<WorkspaceRepository.Target> targets =
        selected(
            request.targetIds(),
            workspaces.targets(workspaceId),
            WorkspaceRepository.Target::id,
            "targetIds");
    List<WorkspaceRepository.ProtocolVariant> protocols =
        selected(
            request.protocolVariantIds(),
            workspaces.protocolVariants(workspaceId),
            WorkspaceRepository.ProtocolVariant::id,
            "protocolVariantIds");
    preflightTargets(targets, protocols);

    long logicalSamples =
        (long) queries.size() * targets.size() * protocols.size() * request.repetitions();
    if (logicalSamples > MAX_LOGICAL_SAMPLES) {
      throw ApiException.invalid(
          "repetitions", "Execution exceeds the 1000 logical sample safety limit");
    }

    Instant createdAt = clock.instant();
    List<EntitySnapshot> entitySnapshots =
        entities.stream()
            .sorted(java.util.Comparator.comparing(WorkspaceRepository.Entity::id))
            .map(
                entity ->
                    new EntitySnapshot(
                        entity.id(),
                        entity.canonicalName(),
                        entity.role().name(),
                        entity.aliases(),
                        entity.domains()))
            .toList();
    List<QuerySnapshot> querySnapshots =
        queries.stream()
            .map(
                query ->
                    new QuerySnapshot(
                        query.id(),
                        query.queryId(),
                        query.revisionId(),
                        query.revision(),
                        query.queryText(),
                        query.label()))
            .toList();
    List<TargetSnapshot> targetSnapshots = targets.stream().map(this::target).toList();
    List<ProtocolVariantSnapshot> protocolSnapshots =
        protocols.stream().map(this::protocol).toList();
    ExecutionConfiguration configuration =
        new ExecutionConfiguration(
            CONFIGURATION_SCHEMA_VERSION,
            access.workspace().organizationId(),
            workspaceId,
            entitySnapshots,
            querySnapshots,
            targetSnapshots,
            protocolSnapshots,
            request.repetitions(),
            request.locale(),
            request.analysisProfile(),
            createdAt);
    String canonicalConfiguration = json.canonical(configuration);
    String configurationSha256 = Json.sha256(canonicalConfiguration);

    List<ApplicationExecutionRepository.NewExecutionItem> items = new ArrayList<>();
    for (QuerySnapshot query : querySnapshots) {
      for (TargetSnapshot target : targetSnapshots) {
        String targetJson = json.canonical(target);
        for (ProtocolVariantSnapshot protocol : protocolSnapshots) {
          String protocolJson = json.canonical(protocol);
          for (int replication = 1; replication <= request.repetitions(); replication++) {
            items.add(
                new ApplicationExecutionRepository.NewExecutionItem(
                    Ids.next(),
                    query.workspaceQueryId(),
                    query.queryRevisionId(),
                    target.targetId(),
                    protocol.protocolVariantId(),
                    replication,
                    targetJson,
                    protocolJson));
          }
        }
      }
    }
    UUID executionId = Ids.next();
    return executions.create(
        new ApplicationExecutionRepository.NewExecution(
            executionId,
            access.workspace().organizationId(),
            workspaceId,
            userId,
            key,
            requestSha256,
            canonicalConfiguration,
            canonicalConfiguration,
            configurationSha256,
            request.repetitions(),
            Math.toIntExact(logicalSamples),
            json.canonical(request.locale()),
            json.canonical(request.analysisProfile()),
            createdAt,
            items));
  }

  public record ExecutionEstimate(int queries, int targets, int protocolVariants, int repetitions,
      long logicalSamples, long estimatedCaptureRequests, long maximumPossibleJudgeCalls) {}

  @Transactional
  public ExecutionEstimate estimate(UUID userId, UUID workspaceId, CreateRequest request, int analysisMaxAttempts) {
    validateRequest(request);
    var access = workspaces.access(userId, workspaceId, true).orElseThrow(() -> ApiException.missing("workspaceId"));
    requireWriter(access.role());
    if (workspaces.entities(workspaceId).stream().filter(e -> e.role() == WorkspaceEntityRole.OWNED).count() != 1) {
      throw ApiException.invalid("entities", "Exactly one active owned entity is required");
    }
    var queries = selected(request.workspaceQueryIds(), workspaces.queries(workspaceId), WorkspaceRepository.WorkspaceQuery::id, "workspaceQueryIds");
    var targets = selected(request.targetIds(), workspaces.targets(workspaceId), WorkspaceRepository.Target::id, "targetIds");
    var protocols = selected(request.protocolVariantIds(), workspaces.protocolVariants(workspaceId), WorkspaceRepository.ProtocolVariant::id, "protocolVariantIds");
    preflightTargets(targets, protocols);
    long samples = (long) queries.size() * targets.size() * protocols.size() * request.repetitions();
    if (samples > MAX_LOGICAL_SAMPLES) throw ApiException.invalid("repetitions", "Execution exceeds the 1000 logical sample safety limit");
    // Three semantic analyzers can each call a judge once in every durable item attempt.
    return new ExecutionEstimate(queries.size(), targets.size(), protocols.size(), request.repetitions(),
        samples, samples, Math.multiplyExact(samples, 3L * analysisMaxAttempts));
  }

  @Transactional(readOnly = true)
  public ApplicationExecutionRepository.ExecutionDetail detail(UUID userId, UUID workspaceId, UUID executionId) {
    requireReadAccess(userId, workspaceId);
    return executions.detail(workspaceId, executionId).orElseThrow(() -> ApiException.missing("executionId"));
  }

  @Transactional(readOnly = true)
  public List<ApplicationExecutionRepository.ExecutionDetail> list(UUID userId, UUID workspaceId, int page) {
    requireReadAccess(userId, workspaceId);
    if (page < 0 || page > 10000) throw ApiException.invalid("page", "Invalid page");
    return executions.list(workspaceId, 50, page * 50);
  }

  private void requireReadAccess(UUID userId, UUID workspaceId) {
    workspaces.access(userId, workspaceId, false).orElseThrow(() -> ApiException.missing("workspaceId"));
  }

  private void preflightTargets(
      List<WorkspaceRepository.Target> targets,
      List<WorkspaceRepository.ProtocolVariant> protocols) {
    for (WorkspaceRepository.Target value : targets) {
      ExecutionTarget target =
          new ExecutionTarget(
              value.provider(), value.surface(), value.model(), value.credentialProfileId());
      var capability = capabilities.requireOperational(target, "targetIds");
      var adapter = providers.resolve(target);
      for (WorkspaceRepository.ProtocolVariant protocol : protocols) {
        ProbeSpecification.SearchMode searchMode =
            ProbeSpecification.SearchMode.valueOf(protocol.webSearch());
        if (searchMode != ProbeSpecification.SearchMode.OFF
            && !capability.webSearchSupported()) {
          throw ApiException.invalid("protocolVariantIds", "Target does not support web search");
        }
        adapter.validate(
            target,
            new ProbeSpecification.Protocol(
                protocol.protocolKey(),
                protocol.version(),
                protocol.instructions(),
                searchMode,
                protocol.maxOutputTokens()));
      }
    }
  }

  @SuppressWarnings("unchecked")
  private TargetSnapshot target(WorkspaceRepository.Target value) {
    return new TargetSnapshot(
        value.id(),
        value.provider(),
        value.surface(),
        value.model(),
        value.credentialProfileId(),
        json.read(value.optionsJson(), Map.class));
  }

  private ProtocolVariantSnapshot protocol(WorkspaceRepository.ProtocolVariant value) {
    return new ProtocolVariantSnapshot(
        value.id(),
        value.protocolKey(),
        value.version(),
        value.instructions(),
        value.webSearch(),
        value.maxOutputTokens());
  }

  private static void validateRequest(CreateRequest request) {
    if (request == null) {
      throw ApiException.invalid("body", "Execution request is required");
    }
    requireIds(request.workspaceQueryIds(), "workspaceQueryIds");
    requireIds(request.targetIds(), "targetIds");
    requireIds(request.protocolVariantIds(), "protocolVariantIds");
    if (request.repetitions() < 1 || request.repetitions() > 100) {
      throw ApiException.invalid("repetitions", "Use 1 to 100 repetitions");
    }
    LocaleSnapshot locale = request.locale();
    if (locale == null
        || locale.language() == null
        || !locale.language().matches("[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*")
        || locale.country() == null
        || !locale.country().matches("[A-Z]{2}")) {
      throw ApiException.invalid("locale", "Language and ISO country are required");
    }
    try {
      ZoneId.of(locale.timezone());
    } catch (Exception error) {
      throw ApiException.invalid("locale.timezone", "Valid timezone required");
    }
    AnalysisProfile profile = request.analysisProfile();
    if (profile == null
        || !"analysis-profile/1.0".equals(profile.schemaVersion())
        || profile.analyzers() == null
        || profile.analyzers().size() != SUPPORTED_ANALYZERS.size()
        || profile.analyzers().stream()
            .anyMatch(value -> value == null || !SUPPORTED_ANALYZERS.contains(value))
        || !new HashSet<>(profile.analyzers()).equals(SUPPORTED_ANALYZERS)) {
      throw ApiException.invalid(
          "analysisProfile", "The complete analysis-profile/1.0 analyzer set is required");
    }
  }

  private static void requireIds(List<UUID> values, String field) {
    if (values == null
        || values.isEmpty()
        || values.size() > 100
        || values.stream().anyMatch(java.util.Objects::isNull)
        || new HashSet<>(values).size() != values.size()) {
      throw ApiException.invalid(field, "Provide 1 to 100 distinct identifiers");
    }
  }

  private static <T> List<T> selected(
      List<UUID> ids, List<T> available, Function<T, UUID> identifier, String field) {
    Map<UUID, T> byId = new LinkedHashMap<>();
    available.forEach(value -> byId.put(identifier.apply(value), value));
    List<T> result = ids.stream().map(byId::get).toList();
    if (result.stream().anyMatch(java.util.Objects::isNull)) {
      throw ApiException.missing(field);
    }
    return result;
  }

  private static void requireWriter(OrganizationRole role) {
    if (role == OrganizationRole.MEMBER) {
      throw new ApiException(403, "workspaceId", "Workspace write access is required");
    }
  }

  private static String required(String value, String field, int maxLength) {
    if (value == null || value.isBlank() || value.length() > maxLength) {
      throw ApiException.invalid(field, "Required, maximum " + maxLength + " characters");
    }
    return value.strip();
  }
}
