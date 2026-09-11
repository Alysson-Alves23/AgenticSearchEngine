package dev.agentvisibility.workspace.api;

import com.fasterxml.jackson.databind.JsonNode;
import dev.agentvisibility.identity.application.AuthenticatedPrincipal;
import dev.agentvisibility.provider.application.ProviderCapabilityService;
import dev.agentvisibility.shared.Json;
import dev.agentvisibility.workspace.application.WorkspaceRepository;
import dev.agentvisibility.workspace.application.WorkspaceService;
import dev.agentvisibility.workspace.domain.WorkspaceEntityRole;
import dev.agentvisibility.workspace.domain.WorkspaceState;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/workspaces")
public class WorkspaceController {
  public record CreateWorkspaceInput(
      @NotNull UUID organizationId,
      @NotBlank @Size(max = 200) String name,
      @Size(max = 100) String slug) {}

  public record UpdateWorkspaceInput(
      @Size(max = 200) String name,
      @Size(max = 100) String slug,
      WorkspaceState state) {}

  public record EntityInput(
      @NotBlank @Size(max = 200) String canonicalName, @NotNull WorkspaceEntityRole role) {}

  public record AliasInput(@NotBlank @Size(max = 200) String alias) {}

  public record DomainInput(@NotBlank @Size(max = 253) String domain) {}

  public record QueryInput(
      @NotBlank @Size(max = 32000) String queryText, @Size(max = 200) String label) {}

  public record TargetInput(
      @NotBlank @Size(max = 200) String provider,
      @NotBlank @Size(max = 200) String surface,
      @NotBlank @Size(max = 200) String model,
      @NotBlank @Size(max = 200) String credentialProfileId,
      Map<String, Object> options) {}

  public record TargetsInput(@NotNull @Size(max = 50) List<@Valid TargetInput> targets) {}

  public record TargetResponse(
      UUID id,
      UUID workspaceId,
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      JsonNode options,
      WorkspaceState state,
      java.time.Instant createdAt,
      java.time.Instant updatedAt) {}

  public record ProtocolVariantInput(
      @NotBlank @Size(max = 200) String protocolKey,
      @NotBlank @Size(max = 200) String version,
      @Size(max = 32000) String instructions,
      @NotNull String webSearch,
      int maxOutputTokens) {}

  private final WorkspaceService service;
  private final Json json;

  public WorkspaceController(WorkspaceService service, Json json) {
    this.service = service;
    this.json = json;
  }

  @GetMapping
  public List<WorkspaceRepository.Workspace> list(
      @AuthenticationPrincipal AuthenticatedPrincipal principal) {
    return service.list(principal.userId());
  }

  @PostMapping
  @ResponseStatus(HttpStatus.CREATED)
  public WorkspaceRepository.Workspace create(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @Valid @RequestBody CreateWorkspaceInput input) {
    return service.create(principal.userId(), input.organizationId(), input.name(), input.slug());
  }

  @GetMapping("/{workspaceId}")
  public WorkspaceRepository.Workspace get(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId) {
    return service.get(principal.userId(), workspaceId);
  }

  @PatchMapping("/{workspaceId}")
  public WorkspaceRepository.Workspace update(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @Valid @RequestBody UpdateWorkspaceInput input) {
    return service.update(
        principal.userId(), workspaceId, input.name(), input.slug(), input.state());
  }

  @GetMapping("/{workspaceId}/entities")
  public List<WorkspaceRepository.Entity> entities(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId) {
    return service.entities(principal.userId(), workspaceId);
  }

  @PostMapping("/{workspaceId}/entities")
  @ResponseStatus(HttpStatus.CREATED)
  public WorkspaceRepository.Entity createEntity(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @Valid @RequestBody EntityInput input) {
    return service.createEntity(
        principal.userId(), workspaceId, input.canonicalName(), input.role());
  }

  @PostMapping("/{workspaceId}/entities/{entityId}/aliases")
  @ResponseStatus(HttpStatus.CREATED)
  public WorkspaceRepository.EntityAlias addAlias(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @PathVariable UUID entityId,
      @Valid @RequestBody AliasInput input) {
    return service.addAlias(principal.userId(), workspaceId, entityId, input.alias());
  }

  @PostMapping("/{workspaceId}/entities/{entityId}/domains")
  @ResponseStatus(HttpStatus.CREATED)
  public WorkspaceRepository.EntityDomain addDomain(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @PathVariable UUID entityId,
      @Valid @RequestBody DomainInput input) {
    return service.addDomain(principal.userId(), workspaceId, entityId, input.domain());
  }

  @GetMapping("/{workspaceId}/queries")
  public List<WorkspaceRepository.WorkspaceQuery> queries(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId) {
    return service.queries(principal.userId(), workspaceId);
  }

  @PostMapping("/{workspaceId}/queries")
  @ResponseStatus(HttpStatus.CREATED)
  public WorkspaceRepository.WorkspaceQuery createQuery(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @Valid @RequestBody QueryInput input) {
    return service.createQuery(principal.userId(), workspaceId, input.queryText(), input.label());
  }

  @GetMapping("/{workspaceId}/targets")
  public List<TargetResponse> targets(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId) {
    return service.targets(principal.userId(), workspaceId).stream().map(this::target).toList();
  }

  @GetMapping("/{workspaceId}/available-targets")
  public List<ProviderCapabilityService.Capability> availableTargets(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId) {
    return service.availableTargets(principal.userId(), workspaceId);
  }

  @PutMapping("/{workspaceId}/targets")
  public List<TargetResponse> replaceTargets(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @Valid @RequestBody TargetsInput input) {
    List<WorkspaceService.TargetInput> targets =
        input.targets().stream()
            .map(
                value ->
                    new WorkspaceService.TargetInput(
                        value.provider(),
                        value.surface(),
                        value.model(),
                        value.credentialProfileId(),
                        json.write(value.options() == null ? Map.of() : value.options())))
            .toList();
    return service.replaceTargets(principal.userId(), workspaceId, targets).stream()
        .map(this::target)
        .toList();
  }

  @GetMapping("/{workspaceId}/protocol-variants")
  public List<WorkspaceRepository.ProtocolVariant> protocolVariants(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId) {
    return service.protocolVariants(principal.userId(), workspaceId);
  }

  @PostMapping("/{workspaceId}/protocol-variants")
  @ResponseStatus(HttpStatus.CREATED)
  public WorkspaceRepository.ProtocolVariant createProtocolVariant(
      @AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId,
      @Valid @RequestBody ProtocolVariantInput input) {
    return service.createProtocolVariant(
        principal.userId(),
        workspaceId,
        input.protocolKey(),
        input.version(),
        input.instructions(),
        input.webSearch(),
        input.maxOutputTokens());
  }

  private TargetResponse target(WorkspaceRepository.Target value) {
    return new TargetResponse(
        value.id(),
        value.workspaceId(),
        value.provider(),
        value.surface(),
        value.model(),
        value.credentialProfileId(),
        json.tree(value.optionsJson()),
        value.state(),
        value.createdAt(),
        value.updatedAt());
  }
}
