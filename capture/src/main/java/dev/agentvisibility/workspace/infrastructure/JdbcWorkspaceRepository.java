package dev.agentvisibility.workspace.infrastructure;

import dev.agentvisibility.identity.domain.OrganizationRole;
import dev.agentvisibility.workspace.application.WorkspaceRepository;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import dev.agentvisibility.workspace.domain.WorkspaceState;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcWorkspaceRepository implements WorkspaceRepository {
  private final JdbcTemplate jdbc;
  private final RowMapper<Workspace> workspaceMapper =
      (result, row) ->
          new Workspace(
              result.getObject("id", UUID.class),
              result.getObject("organization_id", UUID.class),
              result.getString("name"),
              result.getString("slug"),
              WorkspaceState.valueOf(result.getString("state")),
              result.getTimestamp("created_at").toInstant(),
              result.getTimestamp("updated_at").toInstant());
  private final RowMapper<Target> targetMapper =
      (result, row) ->
          new Target(
              result.getObject("id", UUID.class),
              result.getObject("workspace_id", UUID.class),
              result.getString("provider_id"),
              result.getString("surface_id"),
              result.getString("model_id"),
              result.getString("credential_profile_id"),
              result.getString("options"),
              WorkspaceState.valueOf(result.getString("state")),
              result.getTimestamp("created_at").toInstant(),
              result.getTimestamp("updated_at").toInstant());
  private final RowMapper<ProtocolVariant> protocolMapper =
      (result, row) ->
          new ProtocolVariant(
              result.getObject("id", UUID.class),
              result.getObject("workspace_id", UUID.class),
              result.getString("protocol_key"),
              result.getString("version"),
              result.getString("instructions"),
              result.getString("web_search"),
              result.getInt("max_output_tokens"),
              WorkspaceState.valueOf(result.getString("state")),
              result.getTimestamp("created_at").toInstant(),
              result.getTimestamp("updated_at").toInstant());

  public JdbcWorkspaceRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  @Override
  public Optional<OrganizationRole> organizationRole(
      UUID userId, UUID organizationId, boolean lock) {
    String sql =
        """
        SELECT m.role
        FROM app.organization_memberships m
        JOIN app.organizations o ON o.id = m.organization_id
        WHERE m.user_id = ? AND m.organization_id = ?
          AND m.state = 'ACTIVE' AND o.state = 'ACTIVE'
        """
            + (lock ? " FOR SHARE OF m, o" : "");
    return jdbc.query(sql, (result, row) -> OrganizationRole.valueOf(result.getString("role")), userId,
            organizationId)
        .stream()
        .findFirst();
  }

  @Override
  public Optional<WorkspaceAccess> access(UUID userId, UUID workspaceId, boolean lock) {
    String sql =
        """
        SELECT w.id, w.organization_id, w.name, w.slug, w.state, w.created_at, w.updated_at,
               m.role
        FROM app.workspaces w
        JOIN app.organizations o ON o.id = w.organization_id
        JOIN app.organization_memberships m ON m.organization_id = w.organization_id
        WHERE w.id = ? AND m.user_id = ?
          AND m.state = 'ACTIVE' AND o.state = 'ACTIVE'
        """
            + (lock ? " FOR SHARE OF w, m, o" : "");
    return jdbc.query(
            sql,
            (result, row) ->
                new WorkspaceAccess(
                    workspaceMapper.mapRow(result, row),
                    OrganizationRole.valueOf(result.getString("role"))),
            workspaceId,
            userId)
        .stream()
        .findFirst();
  }

  @Override
  public List<Workspace> list(UUID userId) {
    return jdbc.query(
        """
        SELECT w.id, w.organization_id, w.name, w.slug, w.state, w.created_at, w.updated_at
        FROM app.workspaces w
        JOIN app.organizations o ON o.id = w.organization_id
        JOIN app.organization_memberships m ON m.organization_id = w.organization_id
        WHERE m.user_id = ? AND m.state = 'ACTIVE' AND o.state = 'ACTIVE'
          AND w.state = 'ACTIVE'
        ORDER BY w.created_at, w.id
        """,
        workspaceMapper,
        userId);
  }

  @Override
  public Workspace createWorkspace(
      UUID workspaceId, UUID organizationId, UUID userId, String name, String slug) {
    return jdbc.queryForObject(
        """
        INSERT INTO app.workspaces (id, organization_id, name, slug, created_by_user_id)
        VALUES (?, ?, ?, ?, ?)
        RETURNING id, organization_id, name, slug, state, created_at, updated_at
        """,
        workspaceMapper,
        workspaceId,
        organizationId,
        name,
        slug,
        userId);
  }

  @Override
  public Workspace updateWorkspace(
      UUID workspaceId, String name, String slug, WorkspaceState state) {
    return jdbc.queryForObject(
        """
        UPDATE app.workspaces
        SET name = ?, slug = ?, state = ?, updated_at = clock_timestamp()
        WHERE id = ?
        RETURNING id, organization_id, name, slug, state, created_at, updated_at
        """,
        workspaceMapper,
        name,
        slug,
        state.name(),
        workspaceId);
  }

  @Override
  public List<Entity> entities(UUID workspaceId) {
    return jdbc.query(
            """
            SELECT id, workspace_id, canonical_name, role, state, created_at, updated_at
            FROM app.workspace_entities
            WHERE workspace_id = ? AND state = 'ACTIVE'
            ORDER BY created_at, id
            """,
            this::entityRow,
            workspaceId)
        .stream()
        .map(this::withEntityDetails)
        .toList();
  }

  @Override
  public Entity createEntity(
      UUID entityId,
      UUID workspaceId,
      String canonicalName,
      String canonicalNameKey,
      WorkspaceEntityRole role) {
    Entity entity =
        jdbc.queryForObject(
            """
            INSERT INTO app.workspace_entities (
              id, workspace_id, canonical_name, canonical_name_key, role
            ) VALUES (?, ?, ?, ?, ?)
            RETURNING id, workspace_id, canonical_name, role, state, created_at, updated_at
            """,
            this::entityRow,
            entityId,
            workspaceId,
            canonicalName,
            canonicalNameKey,
            role.name());
    return withEntityDetails(entity);
  }

  @Override
  public Optional<Entity> entity(UUID workspaceId, UUID entityId) {
    return jdbc.query(
            """
            SELECT id, workspace_id, canonical_name, role, state, created_at, updated_at
            FROM app.workspace_entities
            WHERE workspace_id = ? AND id = ? AND state = 'ACTIVE'
            """,
            this::entityRow,
            workspaceId,
            entityId)
        .stream()
        .findFirst()
        .map(this::withEntityDetails);
  }

  @Override
  public EntityAlias createAlias(
      UUID aliasId, UUID workspaceId, UUID entityId, String alias, String aliasKey) {
    return jdbc.queryForObject(
        """
        INSERT INTO app.workspace_entity_aliases (
          id, workspace_id, entity_id, alias, alias_key
        ) VALUES (?, ?, ?, ?, ?)
        RETURNING id, entity_id, alias, created_at
        """,
        (result, row) ->
            new EntityAlias(
                result.getObject("id", UUID.class),
                result.getObject("entity_id", UUID.class),
                result.getString("alias"),
                result.getTimestamp("created_at").toInstant()),
        aliasId,
        workspaceId,
        entityId,
        alias,
        aliasKey);
  }

  @Override
  public EntityDomain createDomain(
      UUID domainId, UUID workspaceId, UUID entityId, String domain, String domainKey) {
    return jdbc.queryForObject(
        """
        INSERT INTO app.workspace_entity_domains (
          id, workspace_id, entity_id, domain, domain_key
        ) VALUES (?, ?, ?, ?, ?)
        RETURNING id, entity_id, domain, created_at
        """,
        (result, row) ->
            new EntityDomain(
                result.getObject("id", UUID.class),
                result.getObject("entity_id", UUID.class),
                result.getString("domain"),
                result.getTimestamp("created_at").toInstant()),
        domainId,
        workspaceId,
        entityId,
        domain,
        domainKey);
  }

  @Override
  public List<WorkspaceQuery> queries(UUID workspaceId) {
    return jdbc.query(
        """
        SELECT wq.id, wq.workspace_id, wq.query_id, qr.id AS revision_id,
               qr.revision, qr.query_text, wq.label, wq.state,
               wq.created_at, wq.updated_at
        FROM app.workspace_queries wq
        JOIN LATERAL (
          SELECT id, revision, query_text
          FROM public.query_revisions
          WHERE query_id = wq.query_id
          ORDER BY revision DESC
          LIMIT 1
        ) qr ON true
        WHERE wq.workspace_id = ? AND wq.state = 'ACTIVE'
        ORDER BY wq.created_at, wq.id
        """,
        this::queryRow,
        workspaceId);
  }

  @Override
  public WorkspaceQuery createQuery(
      UUID workspaceQueryId, UUID workspaceId, UUID queryId, String label) {
    jdbc.update(
        """
        INSERT INTO app.workspace_queries (id, workspace_id, query_id, label)
        VALUES (?, ?, ?, ?)
        """,
        workspaceQueryId,
        workspaceId,
        queryId,
        label);
    return queries(workspaceId).stream()
        .filter(value -> value.id().equals(workspaceQueryId))
        .findFirst()
        .orElseThrow();
  }

  @Override
  public List<Target> targets(UUID workspaceId) {
    return jdbc.query(
        """
        SELECT id, workspace_id, provider_id, surface_id, model_id,
               credential_profile_id, options, state, created_at, updated_at
        FROM app.workspace_targets
        WHERE workspace_id = ? AND state = 'ACTIVE'
        ORDER BY created_at, id
        """,
        targetMapper,
        workspaceId);
  }

  @Override
  public List<Target> replaceTargets(UUID workspaceId, List<NewTarget> targets) {
    jdbc.update(
        """
        UPDATE app.workspace_targets
        SET state = 'ARCHIVED', updated_at = clock_timestamp()
        WHERE workspace_id = ? AND state = 'ACTIVE'
        """,
        workspaceId);
    for (NewTarget target : targets) {
      jdbc.update(
          """
          INSERT INTO app.workspace_targets (
            id, workspace_id, provider_id, surface_id, model_id,
            credential_profile_id, options
          ) VALUES (?, ?, ?, ?, ?, ?, ?::jsonb)
          ON CONFLICT (workspace_id, provider_id, surface_id, model_id, credential_profile_id)
          DO UPDATE SET options = excluded.options, state = 'ACTIVE',
                        updated_at = clock_timestamp()
          """,
          target.id(),
          workspaceId,
          target.provider(),
          target.surface(),
          target.model(),
          target.credentialProfileId(),
          target.optionsJson());
    }
    return targets(workspaceId);
  }

  @Override
  public List<ProtocolVariant> protocolVariants(UUID workspaceId) {
    return jdbc.query(
        """
        SELECT id, workspace_id, protocol_key, version, instructions,
               web_search, max_output_tokens, state, created_at, updated_at
        FROM app.workspace_protocol_variants
        WHERE workspace_id = ? AND state = 'ACTIVE'
        ORDER BY created_at, id
        """,
        protocolMapper,
        workspaceId);
  }

  @Override
  public ProtocolVariant createProtocolVariant(
      UUID id,
      UUID workspaceId,
      String protocolKey,
      String version,
      String instructions,
      String webSearch,
      int maxOutputTokens) {
    return jdbc.queryForObject(
        """
        INSERT INTO app.workspace_protocol_variants (
          id, workspace_id, protocol_key, version, instructions,
          web_search, max_output_tokens
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        RETURNING id, workspace_id, protocol_key, version, instructions,
                  web_search, max_output_tokens, state, created_at, updated_at
        """,
        protocolMapper,
        id,
        workspaceId,
        protocolKey,
        version,
        instructions,
        webSearch,
        maxOutputTokens);
  }

  private Entity entityRow(ResultSet result, int row) throws SQLException {
    return new Entity(
        result.getObject("id", UUID.class),
        result.getObject("workspace_id", UUID.class),
        result.getString("canonical_name"),
        WorkspaceEntityRole.valueOf(result.getString("role")),
        WorkspaceState.valueOf(result.getString("state")),
        List.of(),
        List.of(),
        result.getTimestamp("created_at").toInstant(),
        result.getTimestamp("updated_at").toInstant());
  }

  private Entity withEntityDetails(Entity entity) {
    List<String> aliases =
        jdbc.queryForList(
            """
            SELECT alias FROM app.workspace_entity_aliases
            WHERE workspace_id = ? AND entity_id = ? ORDER BY created_at, id
            """,
            String.class,
            entity.workspaceId(),
            entity.id());
    List<String> domains =
        jdbc.queryForList(
            """
            SELECT domain FROM app.workspace_entity_domains
            WHERE workspace_id = ? AND entity_id = ? ORDER BY created_at, id
            """,
            String.class,
            entity.workspaceId(),
            entity.id());
    return new Entity(
        entity.id(),
        entity.workspaceId(),
        entity.canonicalName(),
        entity.role(),
        entity.state(),
        aliases,
        domains,
        entity.createdAt(),
        entity.updatedAt());
  }

  private WorkspaceQuery queryRow(ResultSet result, int row) throws SQLException {
    return new WorkspaceQuery(
        result.getObject("id", UUID.class),
        result.getObject("workspace_id", UUID.class),
        result.getObject("query_id", UUID.class),
        result.getObject("revision_id", UUID.class),
        result.getInt("revision"),
        result.getString("query_text"),
        result.getString("label"),
        WorkspaceState.valueOf(result.getString("state")),
        result.getTimestamp("created_at").toInstant(),
        result.getTimestamp("updated_at").toInstant());
  }
}
