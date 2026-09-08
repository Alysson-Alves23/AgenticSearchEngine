from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from agent_visibility_analysis.api.brand_service import (
    AnalysisTrace,
    BrandDetail,
    DashboardBrandService,
    RankingRelationProjection,
)
from agent_visibility_analysis.api.dependencies import get_brand_service
from agent_visibility_analysis.api.models import (
    AnalysisEvidenceTrace,
    BrandCitationSupportObservation,
    BrandComparisonResponse,
    BrandDetailResponse,
    BrandListResponse,
    BrandPerceptionObservation,
    BrandRankingObservation,
    BrandRankingRelationObservation,
    BrandRecommendationExample,
    BrandRunOccurrence,
    ComparisonRankingObservation,
    OverviewEntityMetricSummary,
)
from agent_visibility_analysis.api.overview_service import NamedEntityMetric

router = APIRouter(prefix="/api/v1/metric-snapshots", tags=["brands"])


def _brand(item: NamedEntityMetric) -> OverviewEntityMetricSummary:
    return OverviewEntityMetricSummary(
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
) -> ComparisonRankingObservation:
    return ComparisonRankingObservation(
        **_trace(item.trace).model_dump(),
        ahead_entity_id=item.relation.ahead_entity_id,
        behind_entity_id=item.relation.behind_entity_id,
        evidence=item.relation.evidence,
    )


@router.get("/{snapshot_id}/brands", response_model=BrandListResponse)
def list_brands(
    snapshot_id: UUID,
    service: Annotated[DashboardBrandService, Depends(get_brand_service)],
) -> BrandListResponse:
    result = service.list_brands(snapshot_id)
    return BrandListResponse(
        snapshot_id=result.snapshot_id,
        items=[_brand(item) for item in result.items],
    )


@router.get(
    "/{snapshot_id}/brands/{entity_id}",
    response_model=BrandDetailResponse,
)
def get_brand(
    snapshot_id: UUID,
    entity_id: UUID,
    service: Annotated[DashboardBrandService, Depends(get_brand_service)],
) -> BrandDetailResponse:
    return _brand_detail(service.get_brand(snapshot_id, entity_id))


@router.get(
    "/{snapshot_id}/comparisons",
    response_model=BrandComparisonResponse,
)
def compare_brands(
    snapshot_id: UUID,
    entity_id: Annotated[list[UUID], Query(min_length=2, max_length=5)],
    service: Annotated[DashboardBrandService, Depends(get_brand_service)],
) -> BrandComparisonResponse:
    result = service.compare(snapshot_id, entity_id)
    return BrandComparisonResponse(
        snapshot_id=result.snapshot_id,
        entities=[_brand(item) for item in result.entities],
        direct_ranking_observations=[
            _relation(item) for item in result.direct_ranking_observations
        ],
    )


def _brand_detail(detail: BrandDetail) -> BrandDetailResponse:
    return BrandDetailResponse(
        snapshot_id=detail.snapshot_id,
        brand=_brand(detail.brand),
        run_occurrences=[
            BrandRunOccurrence(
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
            BrandRecommendationExample(
                **_trace(item.trace).model_dump(),
                decision=item.recommendation.decision,
                strength=item.recommendation.strength,
                evidence=item.evidence,
            )
            for item in detail.recommendation_examples
        ],
        perception_observations=[
            BrandPerceptionObservation(
                **_trace(item.trace).model_dump(),
                polarity=item.evidence.polarity,
                start=item.evidence.start,
                end=item.evidence.end,
                text=item.evidence.text,
            )
            for item in detail.perception_observations
        ],
        ranking_observations=[
            BrandRankingObservation(
                **_trace(item.trace).model_dump(),
                position=item.position,
                evidence=list(item.evidence),
            )
            for item in detail.ranking_observations
        ],
        ranking_relations=[
            BrandRankingRelationObservation(
                **_trace(item.trace).model_dump(),
                ahead_entity_id=item.relation.ahead_entity_id,
                behind_entity_id=item.relation.behind_entity_id,
                evidence=item.relation.evidence,
            )
            for item in detail.ranking_relations
        ],
        citation_support_observations=[
            BrandCitationSupportObservation(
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
