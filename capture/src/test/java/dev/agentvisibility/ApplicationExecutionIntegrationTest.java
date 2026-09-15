package dev.agentvisibility;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import dev.agentvisibility.identity.application.IdentityService;
import dev.agentvisibility.provider.application.CatalogRepository;
import dev.agentvisibility.provider.application.ProviderCapabilityRepository;
import dev.agentvisibility.provider.application.ProviderCapabilityRepository.LiveValidationStatus;
import dev.agentvisibility.workflow.application.ApplicationExecutionService;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.AnalysisProfile;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.LocaleSnapshot;
import dev.agentvisibility.workspace.application.WorkspaceService;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import java.util.List;
import java.time.Instant;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.DataIntegrityViolationException;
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
class ApplicationExecutionIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) {
    registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
    registry.add("spring.datasource.username", POSTGRES::getUsername);
    registry.add("spring.datasource.password", POSTGRES::getPassword);
    registry.add("capture.credentials.gemini", () -> "integration-secret");
  }

  @Autowired IdentityService identities;
  @Autowired WorkspaceService workspaces;
  @Autowired ApplicationExecutionService executions;
  @Autowired CatalogRepository catalog;
  @Autowired ProviderCapabilityRepository capabilities;
  @Autowired JdbcTemplate jdbc;

  @BeforeEach
  void clearApplicationState() {
    jdbc.execute("TRUNCATE app.users CASCADE");
  }

  @Test
  void persistedExecutionAndItemsRemainFrozenAndIdempotent() {
    var profile =
        identities.register(
            "execution@example.test",
            "correct-horse-battery-staple",
            "Execution Owner",
            "Execution Organization");
    var membership = profile.memberships().getFirst();
    var workspace =
        workspaces.create(
            profile.userId(), membership.organizationId(), "Execution Workspace", "execution");
    var entity =
        workspaces.createEntity(
            profile.userId(), workspace.id(), "ALLEAD", WorkspaceEntityRole.OWNED);
    workspaces.addAlias(profile.userId(), workspace.id(), entity.id(), "Allead Engine");
    var query =
        workspaces.createQuery(
            profile.userId(), workspace.id(), "Qual plataforma devo escolher?", "Discovery");
    catalog.save(
        new CatalogRepository.Model(
            "gemini", "generate-content", "execution-model", true, true));
    capabilities.save(
        new ProviderCapabilityRepository.Validation(
            "gemini",
            "generate-content",
            "execution-model",
            "gemini",
            true,
            LiveValidationStatus.PASSED,
            "gemini-generate-content",
            "1.0.0",
            "1.0",
            Instant.parse("2026-09-11T12:00:00Z"),
            "integration-test"));
    var target =
        workspaces
            .replaceTargets(
                profile.userId(),
                workspace.id(),
                List.of(
                    new WorkspaceService.TargetInput(
                        "gemini",
                        "generate-content",
                        "execution-model",
                        "gemini",
                        "{\"temperature\":0.1}")))
            .getFirst();
    var protocol =
        workspaces.createProtocolVariant(
            profile.userId(),
            workspace.id(),
            "organic",
            "1.0",
            "Answer from observable evidence.",
            "AUTO",
            512);
    var request =
        new ApplicationExecutionService.CreateRequest(
            List.of(query.id()),
            List.of(target.id()),
            List.of(protocol.id()),
            2,
            new LocaleSnapshot("pt-BR", "BR", "America/Sao_Paulo", "São Paulo", "SP"),
            new AnalysisProfile(
                "analysis-profile/1.0",
                List.of(
                    "entity_mention",
                    "recommendation",
                    "perception",
                    "ranking",
                    "citation_attribution")));

    var first = executions.create(profile.userId(), workspace.id(), "execution-1", request);
    var replay = executions.create(profile.userId(), workspace.id(), "execution-1", request);

    assertThat(replay.id()).isEqualTo(first.id());
    assertThat(first.logicalSamples()).isEqualTo(2);
    assertThat(jdbc.queryForObject("SELECT count(*) FROM app.executions", Integer.class))
        .isEqualTo(1);
    assertThat(
            jdbc.queryForObject(
                "SELECT capture_queued FROM app.executions WHERE id = ?",
                Integer.class,
                first.id()))
        .isEqualTo(2);
    assertThat(
            jdbc.queryForObject(
                "SELECT count(*) FROM app.execution_items WHERE execution_id = ?",
                Integer.class,
                first.id()))
        .isEqualTo(2);
    assertThat(
            jdbc.queryForObject(
                "SELECT bool_and(target_snapshot IS NOT NULL AND protocol_variant_snapshot IS NOT NULL)"
                    + " FROM app.execution_items WHERE execution_id = ?",
                Boolean.class,
                first.id()))
        .isTrue();
    assertThat(first.configurationJson())
        .contains("Allead Engine", "execution-model", "Qual plataforma devo escolher?");

    assertThat(jdbc.queryForObject("SELECT count(*) FROM app.usage_ledger WHERE execution_id = ? AND event_type = 'RESERVED'",
        Integer.class, first.id())).isEqualTo(2);
    assertThat(jdbc.queryForObject("SELECT sum((usage->>'reserved_capture_calls')::integer) FROM app.usage_ledger WHERE execution_id = ?",
        Integer.class, first.id())).isEqualTo(6);
    jdbc.update("INSERT INTO app.organization_usage_limits VALUES (?,100,10,12,120)", membership.organizationId());
    try (var pool = java.util.concurrent.Executors.newFixedThreadPool(2)) {
      var gate = new java.util.concurrent.CountDownLatch(1);
      java.util.concurrent.Callable<Boolean> create = () -> {
        gate.await();
        try {
          executions.create(profile.userId(), workspace.id(), "quota-" + java.util.UUID.randomUUID(), request);
          return true;
        } catch (dev.agentvisibility.shared.ApiException error) {
          assertThat(error.status()).isEqualTo(429);
          return false;
        }
      };
      var one = pool.submit(create);
      var two = pool.submit(create);
      gate.countDown();
      assertThat(java.util.List.of(one.get(), two.get())).containsExactlyInAnyOrder(true, false);
    } catch (Exception error) { throw new AssertionError(error); }
    assertThat(jdbc.queryForObject("SELECT count(*) FROM app.executions WHERE organization_id = ?",
        Integer.class, membership.organizationId())).isEqualTo(2);

    workspaces.addAlias(profile.userId(), workspace.id(), entity.id(), "ALLEAD Visibility");
    String persisted =
        jdbc.queryForObject(
            "SELECT canonical_configuration FROM app.executions WHERE id = ?",
            String.class,
            first.id());
    assertThat(persisted).isEqualTo(first.canonicalConfiguration()).doesNotContain("Visibility\"");
    assertThatThrownBy(
            () ->
                jdbc.update(
                    "UPDATE app.executions SET configuration = '{\"changed\":true}'::jsonb WHERE id = ?",
                    first.id()))
        .isInstanceOf(DataIntegrityViolationException.class);
  }
}
