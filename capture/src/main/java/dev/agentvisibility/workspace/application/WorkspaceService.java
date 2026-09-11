package dev.agentvisibility.workspace.application;

import dev.agentvisibility.identity.domain.OrganizationRole;
import dev.agentvisibility.probe.application.ProbeService;
import dev.agentvisibility.provider.application.CatalogRepository;
import dev.agentvisibility.provider.application.ProviderRegistry;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.Ids;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import dev.agentvisibility.workspace.domain.WorkspaceState;
import java.net.IDN;
import java.text.Normalizer;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class WorkspaceService {
  public record TargetInput(
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      String optionsJson) {}

  private final WorkspaceRepository repository;
  private final ProbeService probes;
  private final CatalogRepository catalog;
  private final ProviderRegistry providers;

  public WorkspaceService(
      WorkspaceRepository repository,
      ProbeService probes,
      CatalogRepository catalog,
      ProviderRegistry providers) {
    this.repository = repository;
    this.probes = probes;
    this.catalog = catalog;
    this.providers = providers;
  }

  @Transactional(readOnly = true)
  public List<WorkspaceRepository.Workspace> list(UUID userId) {
    return repository.list(userId);
  }

  @Transactional(readOnly = true)
  public WorkspaceRepository.Workspace get(UUID userId, UUID workspaceId) {
    return access(userId, workspaceId, false).workspace();
  }

  @Transactional
  public WorkspaceRepository.Workspace create(
      UUID userId, UUID organizationId, String name, String requestedSlug) {
    OrganizationRole role =
        repository
            .organizationRole(userId, organizationId, true)
            .orElseThrow(() -> ApiException.missing("organizationId"));
    requireWriter(role);
    UUID workspaceId = Ids.next();
    String cleanName = required(name, "name", 200);
    String slug = slug(requestedSlug, cleanName, workspaceId);
    return repository.createWorkspace(workspaceId, organizationId, userId, cleanName, slug);
  }

  @Transactional
  public WorkspaceRepository.Workspace update(
      UUID userId,
      UUID workspaceId,
      String requestedName,
      String requestedSlug,
      WorkspaceState requestedState) {
    WorkspaceRepository.WorkspaceAccess access = access(userId, workspaceId, true);
    requireWriter(access.role());
    if (requestedName == null && requestedSlug == null && requestedState == null) {
      throw ApiException.invalid("body", "At least one workspace field is required");
    }
    String name =
        requestedName == null ? access.workspace().name() : required(requestedName, "name", 200);
    String slug =
        requestedSlug == null
            ? access.workspace().slug()
            : slug(requestedSlug, name, workspaceId);
    WorkspaceState state = requestedState == null ? access.workspace().state() : requestedState;
    return repository.updateWorkspace(workspaceId, name, slug, state);
  }

  @Transactional(readOnly = true)
  public List<WorkspaceRepository.Entity> entities(UUID userId, UUID workspaceId) {
    access(userId, workspaceId, false);
    return repository.entities(workspaceId);
  }

  @Transactional
  public WorkspaceRepository.Entity createEntity(
      UUID userId,
      UUID workspaceId,
      String canonicalName,
      WorkspaceEntityRole role) {
    requireWriter(access(userId, workspaceId, true).role());
    String name = required(canonicalName, "canonicalName", 200);
    if (role == null) {
      throw ApiException.invalid("role", "Entity role is required");
    }
    return repository.createEntity(Ids.next(), workspaceId, name, textKey(name), role);
  }

  @Transactional
  public WorkspaceRepository.EntityAlias addAlias(
      UUID userId, UUID workspaceId, UUID entityId, String alias) {
    requireWriter(access(userId, workspaceId, true).role());
    requireEntity(workspaceId, entityId);
    String value = required(alias, "alias", 200);
    return repository.createAlias(Ids.next(), workspaceId, entityId, value, textKey(value));
  }

  @Transactional
  public WorkspaceRepository.EntityDomain addDomain(
      UUID userId, UUID workspaceId, UUID entityId, String domain) {
    requireWriter(access(userId, workspaceId, true).role());
    requireEntity(workspaceId, entityId);
    String value = required(domain, "domain", 253).toLowerCase(Locale.ROOT);
    if (value.contains("://") || value.contains("/") || value.contains(":") || value.startsWith("*.")) {
      throw ApiException.invalid("domain", "Use a registrable host name without scheme or path");
    }
    String key;
    try {
      key = IDN.toASCII(value, IDN.USE_STD3_ASCII_RULES).toLowerCase(Locale.ROOT);
    } catch (IllegalArgumentException error) {
      throw ApiException.invalid("domain", "Invalid domain name");
    }
    if (!key.contains(".") || key.length() > 253) {
      throw ApiException.invalid("domain", "Invalid domain name");
    }
    return repository.createDomain(Ids.next(), workspaceId, entityId, value, key);
  }

  @Transactional(readOnly = true)
  public List<WorkspaceRepository.WorkspaceQuery> queries(UUID userId, UUID workspaceId) {
    access(userId, workspaceId, false);
    return repository.queries(workspaceId);
  }

  @Transactional
  public WorkspaceRepository.WorkspaceQuery createQuery(
      UUID userId, UUID workspaceId, String queryText, String label) {
    requireWriter(access(userId, workspaceId, true).role());
    String text = required(queryText, "queryText", 32000);
    String cleanLabel = optional(label, "label", 200);
    var revision = probes.createQuery(text);
    return repository.createQuery(Ids.next(), workspaceId, revision.queryId(), cleanLabel);
  }

  @Transactional(readOnly = true)
  public List<WorkspaceRepository.Target> targets(UUID userId, UUID workspaceId) {
    access(userId, workspaceId, false);
    return repository.targets(workspaceId);
  }

  @Transactional
  public List<WorkspaceRepository.Target> replaceTargets(
      UUID userId, UUID workspaceId, List<TargetInput> targets) {
    requireWriter(access(userId, workspaceId, true).role());
    if (targets == null || targets.size() > 50) {
      throw ApiException.invalid("targets", "At most 50 targets are allowed");
    }
    Set<String> identities = new HashSet<>();
    List<WorkspaceRepository.NewTarget> values =
        targets.stream()
            .map(
                input -> {
                  String provider = identifier(input.provider(), "provider");
                  String surface = identifier(input.surface(), "surface");
                  String model = identifier(input.model(), "model");
                  String credential =
                      identifier(input.credentialProfileId(), "credentialProfileId");
                  ExecutionTarget target =
                      new ExecutionTarget(provider, surface, model, credential);
                  providers.resolve(target);
                  catalog
                      .availability(target)
                      .filter(CatalogRepository.TargetAvailability::active)
                      .orElseThrow(
                          () -> ApiException.invalid("targets", "Target is not active"));
                  String identity = provider + "\n" + surface + "\n" + model + "\n" + credential;
                  if (!identities.add(identity)) {
                    throw ApiException.invalid("targets", "Duplicate target");
                  }
                  return new WorkspaceRepository.NewTarget(
                      Ids.next(),
                      provider,
                      surface,
                      model,
                      credential,
                      input.optionsJson() == null ? "{}" : input.optionsJson());
                })
            .toList();
    return repository.replaceTargets(workspaceId, values);
  }

  @Transactional(readOnly = true)
  public List<WorkspaceRepository.ProtocolVariant> protocolVariants(
      UUID userId, UUID workspaceId) {
    access(userId, workspaceId, false);
    return repository.protocolVariants(workspaceId);
  }

  @Transactional
  public WorkspaceRepository.ProtocolVariant createProtocolVariant(
      UUID userId,
      UUID workspaceId,
      String protocolKey,
      String version,
      String instructions,
      String webSearch,
      int maxOutputTokens) {
    requireWriter(access(userId, workspaceId, true).role());
    String key = identifier(protocolKey, "protocolKey");
    String cleanVersion = identifier(version, "version");
    String cleanInstructions = optional(instructions, "instructions", 32000);
    if (webSearch == null || !Set.of("OFF", "AUTO", "REQUIRED").contains(webSearch)) {
      throw ApiException.invalid("webSearch", "Unsupported web-search mode");
    }
    if (maxOutputTokens < 16 || maxOutputTokens > 32768) {
      throw ApiException.invalid("maxOutputTokens", "Value must be between 16 and 32768");
    }
    return repository.createProtocolVariant(
        Ids.next(),
        workspaceId,
        key,
        cleanVersion,
        cleanInstructions,
        webSearch,
        maxOutputTokens);
  }

  private WorkspaceRepository.WorkspaceAccess access(UUID userId, UUID workspaceId, boolean lock) {
    return repository
        .access(userId, workspaceId, lock)
        .orElseThrow(() -> ApiException.missing("workspaceId"));
  }

  private void requireEntity(UUID workspaceId, UUID entityId) {
    if (repository.entity(workspaceId, entityId).isEmpty()) {
      throw ApiException.missing("entityId");
    }
  }

  private static void requireWriter(OrganizationRole role) {
    if (role == OrganizationRole.MEMBER) {
      throw new ApiException(403, "workspaceId", "Workspace write access is required");
    }
  }

  private static String slug(String requested, String name, UUID id) {
    String value = requested;
    if (value == null || value.isBlank()) {
      value = name.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", "-");
      value = value.replaceAll("(^-+|-+$)", "");
      if (value.isBlank()) {
        value = "workspace";
      }
      if (value.length() > 80) {
        value = value.substring(0, 80).replaceAll("-+$", "");
      }
      value = value + "-" + id.toString().substring(0, 8);
    } else {
      value = value.strip().toLowerCase(Locale.ROOT);
    }
    if (!value.matches("[a-z0-9](?:[a-z0-9-]{0,98}[a-z0-9])?")) {
      throw ApiException.invalid("slug", "Use lowercase letters, numbers, and hyphens");
    }
    return value;
  }

  private static String identifier(String value, String field) {
    String result = required(value, field, 200);
    if (!result.matches("[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,199}")) {
      throw ApiException.invalid(field, "Invalid identifier");
    }
    return result;
  }

  private static String textKey(String value) {
    return Normalizer.normalize(value, Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).strip();
  }

  private static String required(String value, String field, int maxLength) {
    if (value == null || value.isBlank()) {
      throw ApiException.invalid(field, "Value is required");
    }
    String result = value.strip();
    if (result.length() > maxLength) {
      throw ApiException.invalid(field, "Value is too long");
    }
    return result;
  }

  private static String optional(String value, String field, int maxLength) {
    if (value == null) {
      return null;
    }
    return required(value, field, maxLength);
  }
}
