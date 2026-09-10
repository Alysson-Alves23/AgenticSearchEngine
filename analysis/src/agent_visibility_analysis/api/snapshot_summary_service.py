from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from agent_visibility_analysis.api.snapshot_query_service import (
    AnalysisSnapshotScope,
    ReadModelIntegrityError,
    SnapshotQueryService,
    ValidatedMetricSnapshot,
)
from agent_visibility_analysis.metrics.model import (
    EntityVisibilityMetrics,
    MetricCoverage,
)


@dataclass(frozen=True)
class NamedEntityMetric:
    canonical_name: str
    metrics: EntityVisibilityMetrics


@dataclass(frozen=True)
class SnapshotSummary:
    snapshot: ValidatedMetricSnapshot
    coverage: MetricCoverage
    entities: tuple[NamedEntityMetric, ...]


class SnapshotSummaryQueryService:
    """Project one persisted MetricSnapshot without recalculating metrics."""

    def __init__(self, snapshot_query_service: SnapshotQueryService) -> None:
        self._snapshot_query_service = snapshot_query_service

    def get_overview(self, snapshot_id: UUID) -> SnapshotSummary:
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        return SnapshotSummary(
            snapshot=scope.snapshot,
            coverage=scope.snapshot.document.coverage,
            entities=project_named_entity_metrics(scope),
        )


def project_named_entity_metrics(
    scope: AnalysisSnapshotScope,
) -> tuple[NamedEntityMetric, ...]:
    canonical_names: dict[UUID, str] = {}
    for consolidated in scope.consolidated:
        seen_in_document: set[UUID] = set()
        for observation in consolidated.document.entities:
            if observation.entity_id in seen_in_document:
                raise ReadModelIntegrityError(
                    "Consolidated analysis contains duplicate entities"
                )
            seen_in_document.add(observation.entity_id)
            if observation.mention.entity_id != observation.entity_id:
                raise ReadModelIntegrityError(
                    "Consolidated entity and mention identities differ"
                )
            name = observation.mention.canonical_name
            previous = canonical_names.get(observation.entity_id)
            if previous is not None and previous != name:
                raise ReadModelIntegrityError(
                    "Canonical entity name is inconsistent across snapshot scope"
                )
            canonical_names[observation.entity_id] = name

    named_metrics: list[NamedEntityMetric] = []
    seen_metric_entities: set[UUID] = set()
    for metrics in scope.snapshot.document.entities:
        if metrics.entity_id in seen_metric_entities:
            raise ReadModelIntegrityError(
                "Metric snapshot contains duplicate entity metrics"
            )
        seen_metric_entities.add(metrics.entity_id)
        canonical_name = canonical_names.get(metrics.entity_id)
        if canonical_name is None:
            raise ReadModelIntegrityError(
                "Metric entity has no canonical name in snapshot scope"
            )
        named_metrics.append(
            NamedEntityMetric(
                canonical_name=canonical_name,
                metrics=metrics,
            )
        )
    return tuple(named_metrics)


__all__ = [
    "NamedEntityMetric",
    "SnapshotSummary",
    "SnapshotSummaryQueryService",
    "project_named_entity_metrics",
]

