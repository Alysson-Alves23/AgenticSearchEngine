package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

@Testcontainers
@ActiveProfiles("test")
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
@SpringBootTest
class ApplicationSchemaIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  private static final String HASH = "a".repeat(64);

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) {
    registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
    registry.add("spring.datasource.username", POSTGRES::getUsername);
    registry.add("spring.datasource.password", POSTGRES::getPassword);
  }

  @Autowired JdbcTemplate jdbc;

  @Test
  void migrationCreatesTheCompleteApplicationSchema() {
    List<String> tables =
        jdbc.queryForList(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'app'
            ORDER BY table_name
            """,
            String.class);

    assertThat(tables)
        .containsExactly(
            "execution_items",
            "execution_metric_snapshots",
            "executions",
            "organization_memberships",
            "organization_usage_limits",
            "organizations",
            "provider_model_capabilities",
            "spring_session",
            "spring_session_attributes",
            "usage_ledger",
            "users",
            "workspace_entities",
            "workspace_entity_aliases",
            "workspace_entity_domains",
            "workspace_protocol_variants",
            "workspace_queries",
            "workspace_targets",
            "workspaces");
  }

  @Test
  void tenantKeysPreventCrossOrganizationExecutions() {
    Fixture first = createTenant("first");
    Fixture second = createTenant("second");

    assertThatThrownBy(
            () ->
                jdbc.update(
                    """
                    INSERT INTO app.executions (
                      id, organization_id, workspace_id, created_by_user_id,
                      idempotency_key, request_sha256, status, configuration,
                      canonical_configuration, configuration_sha256, repetitions,
                      locale, analysis_profile
                    ) VALUES (?, ?, ?, ?, ?, ?, 'CREATED', '{}'::jsonb, '{}', ?, 1,
                              '{}'::jsonb, '{}'::jsonb)
                    """,
                    UUID.randomUUID(),
                    first.organizationId(),
                    second.workspaceId(),
                    first.userId(),
                    "cross-tenant",
                    HASH,
                    HASH))
        .hasMessageContaining("violates foreign key constraint");
  }

  @Test
  void executionConfigurationIsImmutableWhileLifecycleCanAdvance() {
    Fixture fixture = createTenant("immutable");
    UUID executionId = createExecution(fixture, "immutable-execution");

    assertThat(jdbc.update("UPDATE app.executions SET status = 'QUEUED' WHERE id = ?", executionId))
        .isEqualTo(1);
    assertThatThrownBy(
            () ->
                jdbc.update(
                    "UPDATE app.executions SET configuration = '{\"changed\":true}'::jsonb WHERE id = ?",
                    executionId))
        .hasMessageContaining("Execution configuration is immutable");
  }

  @Test
  void historyTablesRejectUpdatesAndDeletes() {
    Fixture fixture = createTenant("history");
    UUID executionId = createExecution(fixture, "history-execution");
    UUID metricLinkId = UUID.randomUUID();
    UUID ledgerId = UUID.randomUUID();

    jdbc.update(
        """
        INSERT INTO app.execution_metric_snapshots (
          id, organization_id, workspace_id, execution_id,
          metric_snapshot_id, scope_type
        ) VALUES (?, ?, ?, ?, ?, 'OVERALL')
        """,
        metricLinkId,
        fixture.organizationId(),
        fixture.workspaceId(),
        executionId,
        UUID.randomUUID());
    jdbc.update(
        """
        INSERT INTO app.usage_ledger (
          id, organization_id, workspace_id, execution_id, idempotency_key,
          event_type, provider_id, requested_model, usage
        ) VALUES (?, ?, ?, ?, ?, 'RESERVED', 'gemini', 'gemini-model', '{}'::jsonb)
        """,
        ledgerId,
        fixture.organizationId(),
        fixture.workspaceId(),
        executionId,
        "usage-history");

    assertThatThrownBy(
            () ->
                jdbc.update(
                    "UPDATE app.execution_metric_snapshots SET metric_snapshot_id = ? WHERE id = ?",
                    UUID.randomUUID(),
                    metricLinkId))
        .hasMessageContaining("Application history is append-only");
    assertThatThrownBy(() -> jdbc.update("DELETE FROM app.usage_ledger WHERE id = ?", ledgerId))
        .hasMessageContaining("Application history is append-only");
  }

  private Fixture createTenant(String suffix) {
    UUID userId = UUID.randomUUID();
    UUID organizationId = UUID.randomUUID();
    UUID workspaceId = UUID.randomUUID();
    jdbc.update(
        """
        INSERT INTO app.users (
          id, email, normalized_email, password_hash, display_name
        ) VALUES (?, ?, ?, ?, ?)
        """,
        userId,
        suffix + "@example.test",
        suffix + "@example.test",
        "password-hash-value-" + suffix,
        "User " + suffix);
    jdbc.update(
        """
        INSERT INTO app.organizations (id, name, slug, created_by_user_id)
        VALUES (?, ?, ?, ?)
        """,
        organizationId,
        "Organization " + suffix,
        "organization-" + suffix,
        userId);
    jdbc.update(
        """
        INSERT INTO app.organization_memberships (organization_id, user_id, role)
        VALUES (?, ?, 'OWNER')
        """,
        organizationId,
        userId);
    jdbc.update(
        """
        INSERT INTO app.workspaces (
          id, organization_id, name, slug, created_by_user_id
        ) VALUES (?, ?, ?, ?, ?)
        """,
        workspaceId,
        organizationId,
        "Workspace " + suffix,
        "workspace-" + suffix,
        userId);
    return new Fixture(userId, organizationId, workspaceId);
  }

  private UUID createExecution(Fixture fixture, String idempotencyKey) {
    UUID executionId = UUID.randomUUID();
    jdbc.update(
        """
        INSERT INTO app.executions (
          id, organization_id, workspace_id, created_by_user_id,
          idempotency_key, request_sha256, status, configuration,
          canonical_configuration, configuration_sha256, repetitions,
          locale, analysis_profile
        ) VALUES (?, ?, ?, ?, ?, ?, 'CREATED', '{}'::jsonb, '{}', ?, 1,
                  '{}'::jsonb, '{}'::jsonb)
        """,
        executionId,
        fixture.organizationId(),
        fixture.workspaceId(),
        fixture.userId(),
        idempotencyKey,
        HASH,
        HASH);
    return executionId;
  }

  private record Fixture(UUID userId, UUID organizationId, UUID workspaceId) {}
}
