from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

from agent_visibility_analysis.api.pagination import SnapshotCursor
from agent_visibility_analysis.api.read_repository import (
    CaptureRunRead,
    PersistedMetricSnapshotPage,
    PersistedNormalizationRead,
)
from agent_visibility_analysis.metrics.calculator import (
    ConsolidatedMetricInput,
    MetricsCalculator,
)
from agent_visibility_analysis.metrics.model import (
    MetricSnapshot,
    canonical_document_sha256,
)
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    ConsolidatedProbeAnalysis,
    ConsolidatedProbeSources,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


def uuid_from_int(value: int) -> UUID:
    return UUID(int=value)


def component_reference(value: int, analysis_type: str) -> AnalysisComponentReference:
    return AnalysisComponentReference(
        analysis_id=uuid_from_int(value),
        analysis_type=analysis_type,
        document_sha256=f"{value:064x}"[-64:],
    )


def consolidated_document(
    run_number: int,
    *,
    normalization_number: int | None = None,
) -> ConsolidatedProbeAnalysis:
    base = run_number * 10
    return ConsolidatedProbeAnalysis(
        run_id=uuid_from_int(run_number),
        normalization_id=uuid_from_int(
            normalization_number
            if normalization_number is not None
            else 10_000 + run_number
        ),
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        text_available=True,
        analyzer="consolidated-probe",
        analyzer_version="1.0.0",
        sources=ConsolidatedProbeSources(
            entity_mention=component_reference(base + 1, "entity_mention"),
            recommendation=component_reference(base + 2, "recommendation"),
            perception=component_reference(base + 3, "perception"),
            ranking=component_reference(base + 4, "ranking"),
            citation_attribution=component_reference(
                base + 5,
                "citation_attribution",
            ),
        ),
        entities=[],
        ranking_relations=[],
        citations=[],
        citation_supports=[],
    )


def persisted_consolidated(
    analysis_number: int,
    document: ConsolidatedProbeAnalysis,
    *,
    created_at: datetime | None = None,
) -> PersistedProbeAnalysis:
    document_sha256 = canonical_document_sha256(document)
    return PersistedProbeAnalysis(
        id=uuid_from_int(analysis_number),
        run_id=document.run_id,
        normalization_id=document.normalization_id,
        analysis_type="consolidated_probe",
        schema_version=document.schema_version,
        normalization_status=document.normalization_status.value,
        analyzer=document.analyzer,
        analyzer_version=document.analyzer_version,
        judge=None,
        judge_version=None,
        provider=None,
        requested_model=None,
        reported_model=None,
        prompt_version=None,
        execution_key=f"execution-{analysis_number}",
        document=document.model_dump(mode="json"),
        document_sha256=document_sha256,
        created_at=created_at or datetime(2026, 1, 1, tzinfo=UTC),
    )


def persisted_snapshot(
    snapshot_number: int,
    consolidated: list[PersistedProbeAnalysis],
    *,
    created_at: datetime | None = None,
) -> PersistedMetricSnapshot:
    inputs = [
        ConsolidatedMetricInput(
            reference=AnalysisComponentReference(
                analysis_id=item.id,
                analysis_type="consolidated_probe",
                document_sha256=item.document_sha256,
            ),
            document=ConsolidatedProbeAnalysis.model_validate(item.document),
        )
        for item in consolidated
    ]
    document = MetricsCalculator().calculate(inputs)
    return PersistedMetricSnapshot(
        id=uuid_from_int(snapshot_number),
        metric_set=document.metric_set,
        schema_version=document.schema_version,
        calculator=document.calculator,
        calculator_version=document.calculator_version,
        scope_sha256=document.scope_sha256,
        document=document.model_dump(mode="json"),
        document_sha256=canonical_document_sha256(document),
        created_at=created_at or datetime(2026, 1, 1, tzinfo=UTC),
    )


class MemoryDashboardReadRepository:
    def __init__(
        self,
        snapshots: list[PersistedMetricSnapshot],
        analyses: list[PersistedProbeAnalysis],
        normalizations: list[PersistedNormalizationRead] | None = None,
        capture_runs: list[CaptureRunRead] | None = None,
    ) -> None:
        self.snapshots = {snapshot.id: snapshot for snapshot in snapshots}
        self.analyses = {analysis.id: analysis for analysis in analyses}
        self.normalizations = {
            normalization.id: normalization
            for normalization in (normalizations or [])
        }
        self.capture_runs = {
            run.id: run for run in (capture_runs or [])
        }
        self.find_many_calls = 0
        self.find_many_requested: list[UUID] = []
        self.normalization_batch_calls = 0
        self.capture_batch_calls = 0

    def find_metric_snapshot(
        self,
        snapshot_id: UUID,
    ) -> PersistedMetricSnapshot | None:
        return self.snapshots.get(snapshot_id)

    def list_metric_snapshots(
        self,
        *,
        limit: int,
        cursor: SnapshotCursor | None,
    ) -> PersistedMetricSnapshotPage:
        ordered = sorted(
            self.snapshots.values(),
            key=lambda item: (item.created_at, item.id),
            reverse=True,
        )
        if cursor is not None:
            ordered = [
                item
                for item in ordered
                if (item.created_at, item.id)
                < (cursor.created_at, cursor.snapshot_id)
            ]
        return PersistedMetricSnapshotPage(
            items=tuple(ordered[:limit]),
            has_more=len(ordered) > limit,
        )

    def find_many_analyses(
        self,
        analysis_ids: list[UUID],
    ) -> dict[UUID, PersistedProbeAnalysis]:
        self.find_many_calls += 1
        self.find_many_requested = list(analysis_ids)
        return {
            analysis_id: self.analyses[analysis_id]
            for analysis_id in analysis_ids
            if analysis_id in self.analyses
        }

    def find_many_normalizations(
        self,
        normalization_ids: list[UUID],
    ) -> dict[UUID, PersistedNormalizationRead]:
        self.normalization_batch_calls += 1
        return {
            normalization_id: self.normalizations[normalization_id]
            for normalization_id in normalization_ids
            if normalization_id in self.normalizations
        }

    def find_many_capture_runs(
        self,
        run_ids: list[UUID],
    ) -> dict[UUID, CaptureRunRead]:
        self.capture_batch_calls += 1
        return {
            run_id: self.capture_runs[run_id]
            for run_id in run_ids
            if run_id in self.capture_runs
        }


def three_snapshot_repository() -> MemoryDashboardReadRepository:
    base_time = datetime(2026, 1, 1, tzinfo=UTC)
    analyses = [
        persisted_consolidated(100 + index, consolidated_document(index))
        for index in range(1, 4)
    ]
    snapshots = [
        persisted_snapshot(
            200 + index,
            [analyses[index - 1]],
            created_at=base_time + timedelta(minutes=index),
        )
        for index in range(1, 4)
    ]
    return MemoryDashboardReadRepository(snapshots, analyses)


def replace_snapshot_document(
    snapshot: PersistedMetricSnapshot,
    document: MetricSnapshot | dict[str, object],
    *,
    update_hash: bool,
) -> PersistedMetricSnapshot:
    payload = (
        document.model_dump(mode="json")
        if isinstance(document, MetricSnapshot)
        else document
    )
    document_sha256 = snapshot.document_sha256
    if update_hash:
        document_sha256 = canonical_document_sha256(
            MetricSnapshot.model_validate(payload)
        )
    return replace(
        snapshot,
        document=payload,
        document_sha256=document_sha256,
    )
