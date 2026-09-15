package dev.agentvisibility.workflow.application;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.TargetSnapshot;
import dev.agentvisibility.workflow.domain.ExecutionConfiguration.ProtocolVariantSnapshot;

public interface ExecutionResultRepository {
  record Scope(String scopeType, UUID targetId, UUID protocolVariantId, UUID metricSnapshotId) {}
  record Sample(UUID executionItemId, UUID runId, UUID consolidatedAnalysisId, UUID queryRevisionId,
      int queryRevision, int repetitionIndex, TargetSnapshot target, ProtocolVariantSnapshot protocol) {}
  List<Scope> scopes(UUID workspaceId, UUID executionId);
  Optional<Sample> sample(UUID workspaceId, UUID executionId, UUID runId);
}
