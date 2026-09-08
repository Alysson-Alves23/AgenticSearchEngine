from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError

from agent_visibility_analysis.api.pagination import (
    SnapshotCursor,
    decode_snapshot_cursor,
    encode_snapshot_cursor,
)
from agent_visibility_analysis.api.read_repository import (
    PersistedMetricSnapshotPage,
    ReadRepositoryDataError,
)
from agent_visibility_analysis.metrics.model import (
    MetricSnapshot,
    canonical_document_sha256,
)
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.probe_analysis.model import (
    ConsolidatedProbeAnalysis,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


class MetricSnapshotNotFoundError(LookupError):
    """The requested explicit metric snapshot does not exist."""


class ReadModelIntegrityError(RuntimeError):
    """Persisted evidence cannot form the requested audited read model."""


class DashboardSnapshotReader(Protocol):
    def find_metric_snapshot(
        self,
        snapshot_id: UUID,
    ) -> PersistedMetricSnapshot | None: ...

    def list_metric_snapshots(
        self,
        *,
        limit: int,
        cursor: SnapshotCursor | None,
    ) -> PersistedMetricSnapshotPage: ...

    def find_many_analyses(
        self,
        analysis_ids: list[UUID],
    ) -> dict[UUID, PersistedProbeAnalysis]: ...


@dataclass(frozen=True)
class ValidatedMetricSnapshot:
    persisted: PersistedMetricSnapshot
    document: MetricSnapshot


@dataclass(frozen=True)
class ValidatedConsolidatedAnalysis:
    persisted: PersistedProbeAnalysis
    document: ConsolidatedProbeAnalysis


@dataclass(frozen=True)
class DashboardSnapshotScope:
    snapshot: ValidatedMetricSnapshot
    consolidated: tuple[ValidatedConsolidatedAnalysis, ...]


@dataclass(frozen=True)
class MetricSnapshotHistoryPage:
    items: tuple[ValidatedMetricSnapshot, ...]
    next_cursor: str | None


class DashboardSnapshotService:
    def __init__(self, repository: DashboardSnapshotReader) -> None:
        self._repository = repository

    def list_snapshots(
        self,
        *,
        limit: int,
        cursor: str | None,
    ) -> MetricSnapshotHistoryPage:
        decoded_cursor = (
            decode_snapshot_cursor(cursor) if cursor is not None else None
        )
        try:
            persisted_page = self._repository.list_metric_snapshots(
                limit=limit,
                cursor=decoded_cursor,
            )
        except ReadRepositoryDataError as exc:
            raise ReadModelIntegrityError(
                "Metric snapshot history contains an invalid row"
            ) from exc
        items = tuple(
            self._validate_snapshot(persisted)
            for persisted in persisted_page.items
        )
        next_cursor = None
        if persisted_page.has_more and items:
            last = items[-1].persisted
            next_cursor = encode_snapshot_cursor(
                SnapshotCursor(
                    created_at=last.created_at,
                    snapshot_id=last.id,
                )
            )
        return MetricSnapshotHistoryPage(
            items=items,
            next_cursor=next_cursor,
        )

    def get_scope(self, snapshot_id: UUID) -> DashboardSnapshotScope:
        try:
            persisted_snapshot = self._repository.find_metric_snapshot(
                snapshot_id
            )
        except ReadRepositoryDataError as exc:
            raise ReadModelIntegrityError(
                "Metric snapshot storage row is invalid"
            ) from exc
        if persisted_snapshot is None:
            raise MetricSnapshotNotFoundError(str(snapshot_id))
        snapshot = self._validate_snapshot(persisted_snapshot)
        references = snapshot.document.consolidated_analyses
        expected_ids = [reference.analysis_id for reference in references]
        try:
            persisted_by_id = self._repository.find_many_analyses(expected_ids)
        except ReadRepositoryDataError as exc:
            raise ReadModelIntegrityError(
                "Consolidated analysis storage row is invalid"
            ) from exc
        if set(persisted_by_id) != set(expected_ids):
            missing = set(expected_ids) - set(persisted_by_id)
            unexpected = set(persisted_by_id) - set(expected_ids)
            raise ReadModelIntegrityError(
                "Consolidated scope does not match its references "
                f"(missing={len(missing)}, unexpected={len(unexpected)})"
            )

        consolidated: list[ValidatedConsolidatedAnalysis] = []
        seen_runs: set[UUID] = set()
        for reference in references:
            persisted = persisted_by_id[reference.analysis_id]
            validated = self._validate_consolidated(persisted, reference.document_sha256)
            if validated.document.run_id in seen_runs:
                raise ReadModelIntegrityError(
                    "Snapshot contains multiple consolidated documents for one run"
                )
            seen_runs.add(validated.document.run_id)
            consolidated.append(validated)
        return DashboardSnapshotScope(
            snapshot=snapshot,
            consolidated=tuple(consolidated),
        )

    @staticmethod
    def _validate_snapshot(
        persisted: PersistedMetricSnapshot,
    ) -> ValidatedMetricSnapshot:
        try:
            document = MetricSnapshot.model_validate(persisted.document)
        except ValidationError as exc:
            raise ReadModelIntegrityError(
                "Persisted metric snapshot document is invalid"
            ) from exc
        metadata = (
            persisted.metric_set,
            persisted.schema_version,
            persisted.calculator,
            persisted.calculator_version,
            persisted.scope_sha256,
        )
        document_metadata = (
            document.metric_set,
            document.schema_version,
            document.calculator,
            document.calculator_version,
            document.scope_sha256,
        )
        if metadata != document_metadata:
            raise ReadModelIntegrityError(
                "Metric snapshot row metadata does not match its document"
            )
        if canonical_document_sha256(document) != persisted.document_sha256:
            raise ReadModelIntegrityError(
                "Metric snapshot document hash does not match storage"
            )
        return ValidatedMetricSnapshot(persisted=persisted, document=document)

    @staticmethod
    def _validate_consolidated(
        persisted: PersistedProbeAnalysis,
        referenced_sha256: str,
    ) -> ValidatedConsolidatedAnalysis:
        if persisted.analysis_type != "consolidated_probe":
            raise ReadModelIntegrityError(
                "Metric snapshot references a non-consolidated analysis"
            )
        if persisted.document_sha256 != referenced_sha256:
            raise ReadModelIntegrityError(
                "Consolidated analysis hash differs from snapshot reference"
            )
        try:
            document = ConsolidatedProbeAnalysis.model_validate(
                persisted.document
            )
        except ValidationError as exc:
            raise ReadModelIntegrityError(
                "Persisted consolidated analysis document is invalid"
            ) from exc
        if canonical_document_sha256(document) != persisted.document_sha256:
            raise ReadModelIntegrityError(
                "Consolidated analysis document hash does not match storage"
            )
        if persisted.run_id != document.run_id:
            raise ReadModelIntegrityError(
                "Consolidated analysis run metadata does not match document"
            )
        if persisted.normalization_id != document.normalization_id:
            raise ReadModelIntegrityError(
                "Consolidated normalization metadata does not match document"
            )
        return ValidatedConsolidatedAnalysis(
            persisted=persisted,
            document=document,
        )


__all__ = [
    "DashboardSnapshotScope",
    "DashboardSnapshotService",
    "MetricSnapshotHistoryPage",
    "MetricSnapshotNotFoundError",
    "ReadModelIntegrityError",
    "ValidatedConsolidatedAnalysis",
    "ValidatedMetricSnapshot",
]
