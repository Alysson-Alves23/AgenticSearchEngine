package dev.agentvisibility.workflow.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import dev.agentvisibility.identity.domain.OrganizationRole;
import dev.agentvisibility.provider.application.ProviderCapabilityService;
import dev.agentvisibility.provider.application.ProviderAdapter;
import dev.agentvisibility.provider.application.ProviderRegistry;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.Json;
import dev.agentvisibility.workflow.domain.ApplicationExecution;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.AnalysisProfile;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.LocaleSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionState;
import dev.agentvisibility.workspace.application.WorkspaceRepository;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import dev.agentvisibility.workspace.domain.WorkspaceState;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

class ApplicationExecutionServiceTest {
  private static final Instant NOW = Instant.parse("2026-09-11T12:00:00Z");
  private final WorkspaceRepository workspaces = mock(WorkspaceRepository.class);
  private final ApplicationExecutionRepository executions =
      mock(ApplicationExecutionRepository.class);
  private final ProviderCapabilityService capabilities = mock(ProviderCapabilityService.class);
  private final ProviderAdapter adapter = mock(ProviderAdapter.class);
  private final Json json =
      new Json(
          new ObjectMapper()
              .findAndRegisterModules()
              .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS));
  private final UUID userId = UUID.randomUUID();
  private final UUID organizationId = UUID.randomUUID();
  private final UUID workspaceId = UUID.randomUUID();
  private final UUID ownedEntityId = UUID.randomUUID();
  private final UUID query1 = UUID.randomUUID();
  private final UUID query2 = UUID.randomUUID();
  private final UUID target1 = UUID.randomUUID();
  private final UUID target2 = UUID.randomUUID();
  private final UUID protocol1 = UUID.randomUUID();
  private final UUID protocol2 = UUID.randomUUID();
  private final UUID protocol3 = UUID.randomUUID();
  private ApplicationExecutionService service;

  @BeforeEach
  void setUp() {
    ProviderRegistry providers = new ProviderRegistry(List.of(adapter));
    service =
        new ApplicationExecutionService(
            workspaces,
            executions,
            capabilities,
            providers,
            json,
            Clock.fixed(NOW, ZoneOffset.UTC));

    var workspace =
        new WorkspaceRepository.Workspace(
            workspaceId,
            organizationId,
            "Visibility",
            "visibility",
            WorkspaceState.ACTIVE,
            NOW,
            NOW);
    when(workspaces.access(userId, workspaceId, true))
        .thenReturn(
            Optional.of(new WorkspaceRepository.WorkspaceAccess(workspace, OrganizationRole.OWNER)));
    when(workspaces.entities(workspaceId))
        .thenReturn(
            List.of(
                new WorkspaceRepository.Entity(
                    ownedEntityId,
                    workspaceId,
                    "ALLEAD",
                    WorkspaceEntityRole.OWNED,
                    WorkspaceState.ACTIVE,
                    List.of("Allead Engine"),
                    List.of("allead.com.br"),
                    NOW,
                    NOW)));
    when(workspaces.queries(workspaceId))
        .thenReturn(
            List.of(
                query(query1, "Query one"),
                query(query2, "Query two")));
    when(workspaces.targets(workspaceId))
        .thenReturn(List.of(target(target1, "model-one"), target(target2, "model-two")));
    when(workspaces.protocolVariants(workspaceId))
        .thenReturn(List.of(protocol(protocol1, "organic"), protocol(protocol2, "concise")));
    when(adapter.supports(any())).thenReturn(true);
    when(capabilities.requireOperational(any(), any()))
        .thenReturn(
            new ProviderCapabilityService.Capability(
                "gemini",
                "generate-content",
                "model",
                "gemini",
                true,
                true,
                true,
                true,
                true,
                true,
                true,
                true,
                true,
                "gemini-generate-content",
                "1.0.0",
                "1.0",
                true));
  }

  @Test
  void estimatesValidatedMatrixWithoutCreatingOrSubmittingWork() {
    var estimate = service.estimate(userId, workspaceId, request(3), 3);
    assertThat(estimate.logicalSamples()).isEqualTo(24);
    assertThat(estimate.estimatedCaptureRequests()).isEqualTo(24);
    assertThat(estimate.maximumPossibleJudgeCalls()).isEqualTo(216);
    org.mockito.Mockito.verifyNoInteractions(executions);
  }

  @Test
  void crossTenantReadsDoNotDiscloseExecutionOrCallRepository() {
    when(workspaces.access(userId, workspaceId, false)).thenReturn(Optional.empty());
    assertThatThrownBy(() -> service.detail(userId, workspaceId, UUID.randomUUID()))
        .isInstanceOfSatisfying(ApiException.class, error -> assertThat(error.status()).isEqualTo(404));
    assertThatThrownBy(() -> service.list(userId, workspaceId, 0))
        .isInstanceOfSatisfying(ApiException.class, error -> assertThat(error.status()).isEqualTo(404));
    org.mockito.Mockito.verifyNoInteractions(executions);
  }

  @Test
  void knownExecutionUuidFromAnotherWorkspaceIsNotDisclosed() {
    var access = workspaces.access(userId, workspaceId, true);
    when(workspaces.access(userId, workspaceId, false)).thenReturn(access);
    var executionId = UUID.randomUUID();
    when(executions.detail(workspaceId, executionId)).thenReturn(Optional.empty());
    assertThatThrownBy(() -> service.detail(userId, workspaceId, executionId))
        .isInstanceOfSatisfying(ApiException.class, error -> assertThat(error.status()).isEqualTo(404));
    verify(executions).detail(workspaceId, executionId);
  }

  @Test
  void freezesCanonicalConfigurationAndExpandsQTimesTTimesVTimesRIdempotently()
      throws Exception {
    AtomicReference<ApplicationExecution> stored = new AtomicReference<>();
    when(executions.existing(workspaceId, "execution-key"))
        .thenAnswer(invocation -> Optional.ofNullable(stored.get()));
    when(executions.create(any()))
        .thenAnswer(
            invocation -> {
              ApplicationExecutionRepository.NewExecution value = invocation.getArgument(0);
              ApplicationExecution result = execution(value);
              stored.set(result);
              return result;
            });

    var request = request(3);
    ApplicationExecution first =
        service.create(userId, workspaceId, "execution-key", request);
    ApplicationExecution replay =
        service.create(userId, workspaceId, "execution-key", request);

    assertThat(replay).isEqualTo(first);
    assertThat(first.logicalSamples()).isEqualTo(24);
    assertThat(first.status()).isEqualTo(ExecutionState.CREATED);
    assertThat(Json.sha256(first.canonicalConfiguration()))
        .isEqualTo(first.configurationSha256());
    assertThat(json.canonical(json.tree(first.configurationJson())))
        .isEqualTo(first.canonicalConfiguration());
    var document = json.tree(first.configurationJson());
    assertThat(document.path("schemaVersion").asText())
        .isEqualTo(ApplicationExecutionService.CONFIGURATION_SCHEMA_VERSION);
    assertThat(document.path("entities").get(0).path("aliases").get(0).asText())
        .isEqualTo("Allead Engine");
    assertThat(document.path("targets").get(0).path("options").path("temperature").asDouble())
        .isEqualTo(0.2);
    assertThat(document.path("createdAt").asText()).isEqualTo("2026-09-11T12:00:00Z");

    ArgumentCaptor<ApplicationExecutionRepository.NewExecution> captured =
        ArgumentCaptor.forClass(ApplicationExecutionRepository.NewExecution.class);
    verify(executions).create(captured.capture());
    assertThat(captured.getValue().items()).hasSize(24);
    assertThat(captured.getValue().items())
        .extracting(ApplicationExecutionRepository.NewExecutionItem::replicationIndex)
        .containsOnly(1, 2, 3);
    assertThat(captured.getValue().items())
        .extracting(ApplicationExecutionRepository.NewExecutionItem::targetSnapshotJson)
        .allMatch(value -> value.contains("requestedModel"));
  }

  @Test
  void sameIdempotencyKeyWithDifferentRequestIsRejected() {
    when(executions.existing(workspaceId, "execution-key"))
        .thenReturn(Optional.of(existing("0".repeat(64))));

    assertThatThrownBy(
            () -> service.create(userId, workspaceId, "execution-key", request(2)))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("different execution content");
  }

  @Test
  void requiresExactlyOneOwnedEntityAndCapsTheLogicalMatrix() {
    when(executions.existing(workspaceId, "no-owned")).thenReturn(Optional.empty());
    when(workspaces.entities(workspaceId)).thenReturn(List.of());
    assertThatThrownBy(() -> service.create(userId, workspaceId, "no-owned", request(1)))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("Exactly one active owned entity");

    when(executions.existing(workspaceId, "too-large")).thenReturn(Optional.empty());
    when(workspaces.entities(workspaceId))
        .thenReturn(
            List.of(
                new WorkspaceRepository.Entity(
                    ownedEntityId,
                    workspaceId,
                    "ALLEAD",
                    WorkspaceEntityRole.OWNED,
                    WorkspaceState.ACTIVE,
                    List.of(),
                    List.of(),
                    NOW,
                    NOW)));
    when(workspaces.protocolVariants(workspaceId))
        .thenReturn(
            List.of(
                protocol(protocol1, "organic"),
                protocol(protocol2, "concise"),
                protocol(protocol3, "detailed")));
    var tooLarge =
        new ApplicationExecutionService.CreateRequest(
            List.of(query1, query2),
            List.of(target1, target2),
            List.of(protocol1, protocol2, protocol3),
            100,
            new LocaleSnapshot("pt-BR", "BR", "America/Sao_Paulo", null, null),
            new AnalysisProfile(
                "analysis-profile/1.0",
                List.of(
                    "entity_mention",
                    "recommendation",
                    "perception",
                    "ranking",
                    "citation_attribution")));
    assertThatThrownBy(() -> service.create(userId, workspaceId, "too-large", tooLarge))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("1000 logical sample");
  }

  @Test
  void rejectsAnAnalysisProfileThatCannotRunTheCompleteV1Pipeline() {
    when(executions.existing(workspaceId, "incomplete-analysis")).thenReturn(Optional.empty());
    var incomplete =
        new ApplicationExecutionService.CreateRequest(
            List.of(query1),
            List.of(target1),
            List.of(protocol1),
            1,
            new LocaleSnapshot("pt-BR", "BR", "America/Sao_Paulo", null, null),
            new AnalysisProfile("analysis-profile/1.0", List.of("entity_mention")));

    assertThatThrownBy(
            () -> service.create(userId, workspaceId, "incomplete-analysis", incomplete))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("complete analysis-profile/1.0");
  }

  private ApplicationExecutionService.CreateRequest request(int repetitions) {
    return new ApplicationExecutionService.CreateRequest(
        List.of(query1, query2),
        List.of(target1, target2),
        List.of(protocol1, protocol2),
        repetitions,
        new LocaleSnapshot("pt-BR", "BR", "America/Sao_Paulo", "São Paulo", "SP"),
        new AnalysisProfile(
            "analysis-profile/1.0",
            List.of(
                "entity_mention",
                "recommendation",
                "perception",
                "ranking",
                "citation_attribution")));
  }

  private WorkspaceRepository.WorkspaceQuery query(UUID id, String text) {
    return new WorkspaceRepository.WorkspaceQuery(
        id,
        workspaceId,
        UUID.randomUUID(),
        UUID.randomUUID(),
        1,
        text,
        null,
        WorkspaceState.ACTIVE,
        NOW,
        NOW);
  }

  private WorkspaceRepository.Target target(UUID id, String model) {
    return new WorkspaceRepository.Target(
        id,
        workspaceId,
        "gemini",
        "generate-content",
        model,
        "gemini",
        "{\"temperature\":0.2}",
        WorkspaceState.ACTIVE,
        NOW,
        NOW);
  }

  private WorkspaceRepository.ProtocolVariant protocol(UUID id, String key) {
    return new WorkspaceRepository.ProtocolVariant(
        id,
        workspaceId,
        key,
        "1.0",
        "Answer clearly.",
        "AUTO",
        512,
        WorkspaceState.ACTIVE,
        NOW,
        NOW);
  }

  private ApplicationExecution execution(ApplicationExecutionRepository.NewExecution value) {
    return new ApplicationExecution(
        value.id(),
        value.organizationId(),
        value.workspaceId(),
        value.createdByUserId(),
        value.idempotencyKey(),
        value.requestSha256(),
        ExecutionState.CREATED,
        value.configurationJson(),
        value.canonicalConfiguration(),
        value.configurationSha256(),
        value.repetitions(),
        value.logicalSamples(),
        value.createdAt());
  }

  private ApplicationExecution existing(String requestHash) {
    return new ApplicationExecution(
        UUID.randomUUID(),
        organizationId,
        workspaceId,
        userId,
        "execution-key",
        requestHash,
        ExecutionState.CREATED,
        "{}",
        "{}",
        Json.sha256("{}"),
        1,
        1,
        NOW);
  }
}
