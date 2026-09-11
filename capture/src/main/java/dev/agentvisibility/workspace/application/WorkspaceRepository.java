package dev.agentvisibility.workspace.application;

import dev.agentvisibility.identity.domain.OrganizationRole;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import dev.agentvisibility.workspace.domain.WorkspaceState;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface WorkspaceRepository {
  record Workspace(
      UUID id,
      UUID organizationId,
      String name,
      String slug,
      WorkspaceState state,
      Instant createdAt,
      Instant updatedAt) {}

  record WorkspaceAccess(Workspace workspace, OrganizationRole role) {}

  record Entity(
      UUID id,
      UUID workspaceId,
      String canonicalName,
      WorkspaceEntityRole role,
      WorkspaceState state,
      List<String> aliases,
      List<String> domains,
      Instant createdAt,
      Instant updatedAt) {}

  record EntityAlias(UUID id, UUID entityId, String alias, Instant createdAt) {}

  record EntityDomain(UUID id, UUID entityId, String domain, Instant createdAt) {}

  record WorkspaceQuery(
      UUID id,
      UUID workspaceId,
      UUID queryId,
      UUID revisionId,
      int revision,
      String queryText,
      String label,
      WorkspaceState state,
      Instant createdAt,
      Instant updatedAt) {}

  record Target(
      UUID id,
      UUID workspaceId,
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      String optionsJson,
      WorkspaceState state,
      Instant createdAt,
      Instant updatedAt) {}

  record NewTarget(
      UUID id,
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      String optionsJson) {}

  record ProtocolVariant(
      UUID id,
      UUID workspaceId,
      String protocolKey,
      String version,
      String instructions,
      String webSearch,
      int maxOutputTokens,
      WorkspaceState state,
      Instant createdAt,
      Instant updatedAt) {}

  Optional<OrganizationRole> organizationRole(UUID userId, UUID organizationId, boolean lock);

  Optional<WorkspaceAccess> access(UUID userId, UUID workspaceId, boolean lock);

  List<Workspace> list(UUID userId);

  Workspace createWorkspace(
      UUID workspaceId, UUID organizationId, UUID userId, String name, String slug);

  Workspace updateWorkspace(UUID workspaceId, String name, String slug, WorkspaceState state);

  List<Entity> entities(UUID workspaceId);

  Entity createEntity(
      UUID entityId,
      UUID workspaceId,
      String canonicalName,
      String canonicalNameKey,
      WorkspaceEntityRole role);

  Optional<Entity> entity(UUID workspaceId, UUID entityId);

  EntityAlias createAlias(
      UUID aliasId, UUID workspaceId, UUID entityId, String alias, String aliasKey);

  EntityDomain createDomain(
      UUID domainId, UUID workspaceId, UUID entityId, String domain, String domainKey);

  List<WorkspaceQuery> queries(UUID workspaceId);

  WorkspaceQuery createQuery(
      UUID workspaceQueryId, UUID workspaceId, UUID queryId, String label);

  List<Target> targets(UUID workspaceId);

  List<Target> replaceTargets(UUID workspaceId, List<NewTarget> targets);

  List<ProtocolVariant> protocolVariants(UUID workspaceId);

  ProtocolVariant createProtocolVariant(
      UUID id,
      UUID workspaceId,
      String protocolKey,
      String version,
      String instructions,
      String webSearch,
      int maxOutputTokens);
}
