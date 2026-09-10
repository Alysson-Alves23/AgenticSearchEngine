from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from agent_visibility_analysis.api.dependencies import get_evidence_query_service
from agent_visibility_analysis.api.evidence_query_service import (
    EvidenceFilters,
    EvidenceProjection,
    EvidenceQueryService,
)
from agent_visibility_analysis.api.evidence_types import EvidenceType
from agent_visibility_analysis.api.models import (
    AnalysisComponentProvenanceResponse,
    EvidenceHistoryResponse,
    EvidenceItemResponse,
)
from agent_visibility_analysis.probe_analysis.model import PerceptionPolarity

router = APIRouter(
    prefix="/internal/v1/analysis/metric-snapshots",
    tags=["evidence"],
)


@router.get(
    "/{snapshot_id}/evidence",
    response_model=EvidenceHistoryResponse,
)
def list_evidence(
    snapshot_id: UUID,
    service: Annotated[
        EvidenceQueryService,
        Depends(get_evidence_query_service),
    ],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
    entity_id: UUID | None = None,
    evidence_type: EvidenceType | None = None,
    polarity: PerceptionPolarity | None = None,
    provider: str | None = None,
    model: str | None = None,
    run_id: UUID | None = None,
) -> EvidenceHistoryResponse:
    page = service.list_evidence(
        snapshot_id,
        limit=limit,
        cursor=cursor,
        filters=EvidenceFilters(
            entity_id=entity_id,
            evidence_type=evidence_type,
            polarity=polarity,
            provider=provider,
            model=model,
            run_id=run_id,
        ),
    )
    return EvidenceHistoryResponse(
        snapshot_id=snapshot_id,
        items=[_item(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


def _item(item: EvidenceProjection) -> EvidenceItemResponse:
    persisted = item.source_analysis
    return EvidenceItemResponse(
        run_id=item.run_id,
        entity_id=item.entity_id,
        entity_ids=list(item.entity_ids),
        evidence_type=item.evidence_type,
        start=item.start,
        end=item.end,
        text=item.text,
        language=item.language,
        provider=item.provider,
        surface=item.surface,
        requested_model=item.requested_model,
        reported_model=item.reported_model,
        consolidated_analysis=item.consolidated_analysis,
        source_provenance=AnalysisComponentProvenanceResponse(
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
        ),
        recommendation_decision=item.recommendation_decision,
        recommendation_strength=item.recommendation_strength,
        polarity=item.polarity,
        position=item.position,
        ahead_entity_id=item.ahead_entity_id,
        behind_entity_id=item.behind_entity_id,
        support_index=item.support_index,
        source_indices=list(item.source_indices),
        sources=list(item.sources),
        localization_status=item.localization_status,
    )


__all__ = ["router"]

