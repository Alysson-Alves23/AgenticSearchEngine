package dev.agentvisibility.workflow.application;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;
import dev.agentvisibility.analysis.application.AnalysisClient;
import dev.agentvisibility.analysis.application.AnalysisReadModels.*;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.workflow.domain.ExecutionState;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class ExecutionResultServiceTest {
  final ApplicationExecutionService executions = mock(ApplicationExecutionService.class);
  final ExecutionResultRepository results = mock(ExecutionResultRepository.class);
  final AnalysisClient analysis = mock(AnalysisClient.class);
  final ExecutionResultService service = new ExecutionResultService(executions, results, analysis);
  final UUID user = UUID.randomUUID(), workspace = UUID.randomUUID(), execution = UUID.randomUUID(), snapshot = UUID.randomUUID();

  void ready() {
    when(executions.detail(user,workspace,execution)).thenReturn(new ApplicationExecutionRepository.ExecutionDetail(
        execution, workspace, ExecutionState.COMPLETED, 1, 1, null, null, Instant.now(), null, null, Instant.now(), null));
    when(results.scopes(workspace,execution)).thenReturn(List.of(new ExecutionResultRepository.Scope("OVERALL", null, null, snapshot)));
  }

  @Test void allResultReadsRejectCrossTenantBeforeInternalAccess() {
    when(executions.detail(user,workspace,execution)).thenThrow(ApiException.missing("workspaceId"));
    List<Runnable> calls = List.of(
        () -> service.overview(user,workspace,execution,null,null,"request"),
        () -> service.runs(user,workspace,execution,null,null,25,null,"request"),
        () -> service.run(user,workspace,execution,UUID.randomUUID(),"request"),
        () -> service.brands(user,workspace,execution,null,null,"request"),
        () -> service.brand(user,workspace,execution,UUID.randomUUID(),"request"),
        () -> service.evidence(user,workspace,execution,null,null,25,null,"request"),
        () -> service.comparisons(user,workspace,execution,"request"),
        () -> service.sources(user,workspace,execution,null,null,"request"));
    for (var action : calls) assertThatThrownBy(action::run).isInstanceOf(ApiException.class);
    verifyNoInteractions(analysis, results);
  }

  @Test void propagatesExactSnapshotAndOpaqueCursor() {
    ready();
    var page = new SnapshotRunHistoryResponse(List.of(), "next");
    when(analysis.runs(snapshot,25,"opaque","request")).thenReturn(page);
    assertThat(service.runs(user,workspace,execution,null,null,25,"opaque","request")).isSameAs(page);
    verify(analysis).runs(snapshot,25,"opaque","request");
  }

  @Test void unpublishedResultsAreNotVisible() {
    when(executions.detail(user,workspace,execution)).thenReturn(new ApplicationExecutionRepository.ExecutionDetail(
        execution, workspace, ExecutionState.FINALIZING, 1, 1, null, null, Instant.now(), null, null, null, null));
    assertThatThrownBy(() -> service.overview(user,workspace,execution,null,null,"request"))
        .isInstanceOfSatisfying(ApiException.class, error -> assertThat(error.status()).isEqualTo(409));
    verifyNoInteractions(analysis, results);
  }

  @Test void nonexistentSegmentCannotSelectArbitrarySnapshot() {
    ready();
    assertThatThrownBy(() -> service.overview(user,workspace,execution,UUID.randomUUID(),null,"request"))
        .isInstanceOfSatisfying(ApiException.class, error -> assertThat(error.status()).isEqualTo(404));
    verifyNoInteractions(analysis);
  }

  @Test void knownForeignRunIsRejectedBeforePython() {
    ready();
    assertThatThrownBy(() -> service.run(user,workspace,execution,UUID.randomUUID(),"request"))
        .isInstanceOfSatisfying(ApiException.class, error -> assertThat(error.status()).isEqualTo(404));
    verifyNoInteractions(analysis);
  }
}
