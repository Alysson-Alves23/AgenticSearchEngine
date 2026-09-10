from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from agent_visibility_analysis.api.dependencies import get_run_query_service
from agent_visibility_analysis.api.models import (
    AnalysisComponentProvenanceResponse,
    CaptureRunMetadataResponse,
    NormalizationReadResponse,
    RunComponentProvenanceResponse,
    SnapshotRunDetailResponse,
    SnapshotRunHistoryResponse,
    SnapshotRunListItem,
)
from agent_visibility_analysis.api.run_query_service import (
    RunQueryService,
    SnapshotRunDetail,
    SnapshotRunSummary,
)
from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.model import (
    RecommendationDecision,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)

router = APIRouter(
    prefix="/internal/v1/analysis/metric-snapshots/{snapshot_id}/runs",
    tags=["snapshot-runs"],
)


def _summary(item: SnapshotRunSummary) -> SnapshotRunListItem:
    return SnapshotRunListItem(**item.__dict__)


def _provenance(
    persisted: PersistedProbeAnalysis,
) -> AnalysisComponentProvenanceResponse:
    return AnalysisComponentProvenanceResponse(
        analysis_id=persisted.id,
        analysis_type=persisted.analysis_type,
        document_sha256=persisted.document_sha256,
        analyzer=persisted.analyzer,
        analyzer_version=persisted.analyzer_version,
        judge=persisted.judge,
        judge_version=persisted.judge_version,
        provider=persisted.provider,
        requested_model=persisted.requested_model,
        reported_model=persisted.reported_model,
        prompt_version=persisted.prompt_version,
    )


@router.get("", response_model=SnapshotRunHistoryResponse)
def list_snapshot_runs(
    snapshot_id: UUID,
    service: Annotated[RunQueryService, Depends(get_run_query_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    normalization_status: NormalizationStatus | None = None,
    entity_id: UUID | None = None,
    recommendation_decision: RecommendationDecision | None = None,
) -> SnapshotRunHistoryResponse:
    page = service.list_runs(
        snapshot_id,
        limit=limit,
        cursor=cursor,
        provider=provider,
        model=model,
        normalization_status=normalization_status,
        entity_id=entity_id,
        recommendation_decision=recommendation_decision,
    )
    return SnapshotRunHistoryResponse(
        items=[_summary(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.get("/{run_id}", response_model=SnapshotRunDetailResponse)
def get_snapshot_run(
    snapshot_id: UUID,
    run_id: UUID,
    service: Annotated[RunQueryService, Depends(get_run_query_service)],
) -> SnapshotRunDetailResponse:
    detail = service.get_run(snapshot_id, run_id)
    return _detail_response(detail)


def _detail_response(detail: SnapshotRunDetail) -> SnapshotRunDetailResponse:
    context = detail.context
    consolidated = context.consolidated.document
    normalization = context.normalization
    atomic = detail.atomic
    mention = atomic.entity_mention[1]
    recommendation = atomic.recommendation[1]
    perception = atomic.perception[1]
    ranking = atomic.ranking[1]
    citation = atomic.citation_attribution[1]
    normalization_response = None
    if normalization is not None:
        normalization_response = NormalizationReadResponse(
            id=normalization.persisted.id,
            schema_version=normalization.document.schema_version,
            response=normalization.document.response,
            search=normalization.document.search,
            citations=normalization.document.citations,
            citation_supports=normalization.document.citation_supports,
            provenance=normalization.document.provenance,
            document_sha256=normalization.persisted.document_sha256,
        )
    provider = (
        normalization.document.target.provider
        if normalization is not None
        else context.capture.provider
    )
    surface = (
        normalization.document.target.surface
        if normalization is not None
        else context.capture.surface
    )
    requested_model = (
        normalization.document.target.requested_model
        if normalization is not None
        else context.capture.requested_model
    )
    reported_model = (
        normalization.document.target.reported_model
        if normalization is not None
        else context.capture.reported_model
    )
    return SnapshotRunDetailResponse(
        snapshot_id=detail.snapshot_id,
        run_id=consolidated.run_id,
        consolidated_analysis_id=context.consolidated.persisted.id,
        normalization_id=consolidated.normalization_id,
        normalization_status=consolidated.normalization_status.value,
        language=consolidated.language,
        text_available=consolidated.text_available,
        provider=provider,
        surface=surface,
        requested_model=requested_model,
        reported_model=reported_model,
        query=context.capture.query,
        capture=CaptureRunMetadataResponse(
            outcome=context.capture.outcome,
            http_status=context.capture.http_status,
            started_at=context.capture.started_at,
            finished_at=context.capture.finished_at,
            elapsed_ms=context.capture.elapsed_ms,
            record_sha256=context.capture.record_sha256,
            created_at=context.capture.created_at,
        ),
        normalization=normalization_response,
        entities=consolidated.entities,
        mentions=mention.entities,
        recommendations=recommendation.entities,
        perceptions=perception.entities,
        rankings=ranking.entities,
        ranking_relations=ranking.relations,
        citations=citation.citations,
        citation_supports=citation.supports,
        component_provenance=RunComponentProvenanceResponse(
            consolidated=_provenance(context.consolidated.persisted),
            entity_mention=_provenance(atomic.entity_mention[0]),
            recommendation=_provenance(atomic.recommendation[0]),
            perception=_provenance(atomic.perception[0]),
            ranking=_provenance(atomic.ranking[0]),
            citation_attribution=_provenance(atomic.citation_attribution[0]),
        ),
    )

