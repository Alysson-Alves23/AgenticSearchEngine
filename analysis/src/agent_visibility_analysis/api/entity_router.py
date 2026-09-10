from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from agent_visibility_analysis.api.dependencies import get_entity_service
from agent_visibility_analysis.api.entity_service import (
    AnalysisTrace,
    EntityDetail,
    EntityQueryService,
    RankingRelationProjection,
)
from agent_visibility_analysis.api.models import (
    AnalysisEvidenceTrace,
    EntityCitationSupportObservation,
    EntityComparisonRankingObservation,
    EntityComparisonResponse,
    EntityDetailResponse,
    EntityListResponse,
    EntityMetricSummary,
    EntityPerceptionObservation,
    EntityRankingObservation,
    EntityRankingRelationObservation,
    EntityRecommendationExample,
    EntityRunOccurrence,
)
from agent_visibility_analysis.api.snapshot_summary_service import NamedEntityMetric

router = APIRouter(
    prefix="/internal/v1/analysis/metric-snapshots",
    tags=["entities"],
)


def _entity(item: NamedEntityMetric) -> EntityMetricSummary:
    return EntityMetricSummary(
        canonical_name=item.canonical_name,
        **item.metrics.model_dump(),
    )


def _trace(trace: AnalysisTrace) -> AnalysisEvidenceTrace:
    return AnalysisEvidenceTrace(
        run_id=trace.run_id,
        consolidated_analysis=trace.consolidated_analysis,
        source_analysis=trace.source_analysis,
    )


def _relation(
    item: RankingRelationProjection,
) -> EntityComparisonRankingObservation:
    return EntityComparisonRankingObservation(
        **_trace(item.trace).model_dump(),
        ahead_entity_id=item.relation.ahead_entity_id,
        behind_entity_id=item.relation.behind_entity_id,
        evidence=item.relation.evidence,
    )


@router.get("/{snapshot_id}/brands", response_model=EntityListResponse)
def list_entities(
    snapshot_id: UUID,
    service: Annotated[EntityQueryService, Depends(get_entity_service)],
) -> EntityListResponse:
    result = service.list_entities(snapshot_id)
    return EntityListResponse(
        snapshot_id=result.snapshot_id,
        items=[_entity(item) for item in result.items],
    )


@router.get(
    "/{snapshot_id}/brands/{entity_id}",
    response_model=EntityDetailResponse,
)
def get_entity(
    snapshot_id: UUID,
    entity_id: UUID,
    service: Annotated[EntityQueryService, Depends(get_entity_service)],
) -> EntityDetailResponse:
    return _entity_detail(service.get_entity(snapshot_id, entity_id))


@router.get(
    "/{snapshot_id}/comparisons",
    response_model=EntityComparisonResponse,
)
def compare_entities(
    snapshot_id: UUID,
    entity_id: Annotated[list[UUID], Query(min_length=2, max_length=5)],
    service: Annotated[EntityQueryService, Depends(get_entity_service)],
) -> EntityComparisonResponse:
    result = service.compare_entities(snapshot_id, entity_id)
    return EntityComparisonResponse(
        snapshot_id=result.snapshot_id,
        entities=[_entity(item) for item in result.entities],
        direct_ranking_observations=[
            _relation(item) for item in result.direct_ranking_observations
        ],
    )


def _entity_detail(detail: EntityDetail) -> EntityDetailResponse:
    return EntityDetailResponse(
        snapshot_id=detail.snapshot_id,
        entity=_entity(detail.entity),
        run_occurrences=[
            EntityRunOccurrence(
                **_trace(item.trace).model_dump(),
                normalization_id=item.normalization_id,
                normalization_status=item.normalization_status,
                mentioned=item.mentioned,
                recommendation_decision=item.recommendation.decision,
                ranking_position=item.ranking_position,
                citation_support_count=item.citation_support_count,
            )
            for item in detail.run_occurrences
        ],
        recommendation_examples=[
            EntityRecommendationExample(
                **_trace(item.trace).model_dump(),
                decision=item.recommendation.decision,
                strength=item.recommendation.strength,
                evidence=item.evidence,
            )
            for item in detail.recommendation_examples
        ],
        perception_observations=[
            EntityPerceptionObservation(
                **_trace(item.trace).model_dump(),
                polarity=item.evidence.polarity,
                start=item.evidence.start,
                end=item.evidence.end,
                text=item.evidence.text,
            )
            for item in detail.perception_observations
        ],
        ranking_observations=[
            EntityRankingObservation(
                **_trace(item.trace).model_dump(),
                position=item.position,
                evidence=list(item.evidence),
            )
            for item in detail.ranking_observations
        ],
        ranking_relations=[
            EntityRankingRelationObservation(
                **_trace(item.trace).model_dump(),
                ahead_entity_id=item.relation.ahead_entity_id,
                behind_entity_id=item.relation.behind_entity_id,
                evidence=item.relation.evidence,
            )
            for item in detail.ranking_relations
        ],
        citation_support_observations=[
            EntityCitationSupportObservation(
                **_trace(item.trace).model_dump(),
                support_index=item.support.support_index,
                source_indices=item.support.source_indices,
                sources=list(item.sources),
                localization_status=item.support.localization_status,
                start=item.support.start,
                end=item.support.end,
                text=item.support.text,
            )
            for item in detail.citation_support_observations
        ],
    )


__all__ = ["router"]
