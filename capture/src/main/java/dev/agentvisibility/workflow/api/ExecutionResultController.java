package dev.agentvisibility.workflow.api;

import dev.agentvisibility.identity.application.AuthenticatedPrincipal;
import dev.agentvisibility.analysis.application.AnalysisReadModels.*;
import dev.agentvisibility.workflow.application.ExecutionResultService;
import dev.agentvisibility.workflow.application.ExecutionResultRepository;
import java.util.List;
import java.util.UUID;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/workspaces/{workspaceId}/executions/{executionId}")
public class ExecutionResultController {
  private final ExecutionResultService service;
  public ExecutionResultController(ExecutionResultService service) { this.service = service; }
  private static String requestId(String supplied) {
    return supplied != null && supplied.matches("[A-Za-z0-9._:-]{1,128}") ? supplied : UUID.randomUUID().toString();
  }

  @GetMapping("/overview")
  public MetricSnapshotDetailResponse overview(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @RequestParam(required=false) UUID targetId, @RequestParam(required=false) UUID protocolVariantId, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.overview(principal.userId(), workspaceId, executionId, targetId, protocolVariantId, requestId(correlation));
  }

  @GetMapping("/runs")
  public SnapshotRunHistoryResponse runs(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @RequestParam(required=false) UUID targetId, @RequestParam(required=false) UUID protocolVariantId, @RequestParam(defaultValue="25") int limit, @RequestParam(required=false) String cursor, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.runs(principal.userId(), workspaceId, executionId, targetId, protocolVariantId, limit, cursor, requestId(correlation));
  }

  @GetMapping("/runs/{runId}")
  public ExecutionResultService.RunResult run(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @PathVariable UUID runId, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.run(principal.userId(), workspaceId, executionId, runId, requestId(correlation));
  }

  @GetMapping("/brands")
  public EntityListResponse brands(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @RequestParam(required=false) UUID targetId, @RequestParam(required=false) UUID protocolVariantId, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.brands(principal.userId(), workspaceId, executionId, targetId, protocolVariantId, requestId(correlation));
  }

  @GetMapping("/brands/{entityId}")
  public EntityDetailResponse brand(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @PathVariable UUID entityId, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.brand(principal.userId(), workspaceId, executionId, entityId, requestId(correlation));
  }

  @GetMapping("/evidence")
  public EvidenceHistoryResponse evidence(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @RequestParam(required=false) UUID targetId, @RequestParam(required=false) UUID protocolVariantId, @RequestParam(defaultValue="25") int limit, @RequestParam(required=false) String cursor, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.evidence(principal.userId(), workspaceId, executionId, targetId, protocolVariantId, limit, cursor, requestId(correlation));
  }

  @GetMapping("/comparisons")
  public List<ExecutionResultService.Comparison> comparisons(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId, @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.comparisons(principal.userId(), workspaceId, executionId, requestId(correlation));
  }

  @GetMapping("/scopes")
  public List<ExecutionResultRepository.Scope> scopes(@AuthenticationPrincipal AuthenticatedPrincipal principal, @PathVariable UUID workspaceId, @PathVariable UUID executionId) {
    return service.scopes(principal.userId(), workspaceId, executionId);
  }
  @GetMapping("/sources")
  public SourcesResponse sources(@AuthenticationPrincipal AuthenticatedPrincipal principal,
      @PathVariable UUID workspaceId, @PathVariable UUID executionId,
      @RequestParam(required=false) UUID targetId, @RequestParam(required=false) UUID protocolVariantId,
      @RequestHeader(value="X-Request-ID", required=false) String correlation) {
    return service.sources(principal.userId(), workspaceId, executionId, targetId, protocolVariantId, requestId(correlation));
  }
}
