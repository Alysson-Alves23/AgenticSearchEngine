from __future__ import annotations

from agent_visibility_analysis.metrics.calculator import MetricsCalculator
from agent_visibility_analysis.metrics.model import (
    MetricScope,
    MetricSnapshot,
    canonical_document_sha256,
    scope_sha256,
)
from agent_visibility_analysis.metrics.repository import (
    MetricSnapshotRepository,
    PersistedMetricSnapshot,
)
from agent_visibility_analysis.metrics.service import (
    MetricSourceInvalid,
    MetricsService,
)


class MetricSnapshotCommands:
    def __init__(self, service: MetricsService, repository: MetricSnapshotRepository) -> None:
        self._service = service
        self._repository = repository

    def create(self, scope: MetricScope) -> PersistedMetricSnapshot:
        if not scope.consolidated_analysis_ids:
            raise ValueError("Metric command requires explicit nonempty sources")
        inputs = self._service.resolve_inputs(scope)
        identity = scope_sha256(
            [item.reference for item in inputs],
            calculator=MetricsCalculator.NAME,
            calculator_version=MetricsCalculator.VERSION,
            schema_version=MetricSnapshot.SCHEMA_VERSION,
        )
        existing = self._repository.find_by_scope(identity)
        if existing is not None:
            document = MetricSnapshot.model_validate(existing.document)
            if (document.scope_sha256 != identity
                    or canonical_document_sha256(document) != existing.document_sha256):
                raise MetricSourceInvalid("Stored metric snapshot integrity failure")
            return existing
        snapshot = MetricsCalculator().calculate(inputs)
        snapshot_id = self._repository.save(snapshot)
        persisted = self._repository.find(snapshot_id)
        if persisted is None:
            raise RuntimeError("Saved metric snapshot unavailable")
        return persisted
