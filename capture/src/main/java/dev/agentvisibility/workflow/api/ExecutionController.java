package dev.agentvisibility.workflow.api;

import dev.agentvisibility.identity.application.AuthenticatedPrincipal;
import dev.agentvisibility.workflow.application.ApplicationExecutionService;
import dev.agentvisibility.workflow.application.ApplicationExecutionRepository.ExecutionDetail;
import dev.agentvisibility.workflow.infrastructure.ExecutionOrchestratorSettings;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/workspaces/{workspaceId}/executions")
public class ExecutionController {
  private final ApplicationExecutionService service;
  private final ExecutionOrchestratorSettings settings;

  public ExecutionController(ApplicationExecutionService service, ExecutionOrchestratorSettings settings) {
    this.service = service;
    this.settings = settings;
  }

  @PostMapping
  @ResponseStatus(HttpStatus.CREATED)
  public ExecutionDetail create(@AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId, @RequestHeader("Idempotency-Key") String key,
      @RequestBody ApplicationExecutionService.CreateRequest request) {
    var execution = service.create(principal.userId(), workspaceId, key, request);
    return service.detail(principal.userId(), workspaceId, execution.id());
  }

  @PostMapping("/estimate")
  public ApplicationExecutionService.ExecutionEstimate estimate(
      @AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId,
      @RequestBody ApplicationExecutionService.CreateRequest request) {
    return service.estimate(principal.userId(), workspaceId, request, settings.analysisMaxAttempts());
  }

  @GetMapping
  public List<ExecutionDetail> list(@AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId, @RequestParam(defaultValue = "0") int page) {
    return service.list(principal.userId(), workspaceId, page);
  }

  @GetMapping("/{executionId}")
  public ExecutionDetail detail(@AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId, @PathVariable UUID executionId) {
    return service.detail(principal.userId(), workspaceId, executionId);
  }
}
