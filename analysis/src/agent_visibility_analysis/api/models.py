from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from agent_visibility_analysis.metrics.model import (
    EntityVisibilityMetrics,
    MetricCoverage,
)
from agent_visibility_analysis.normalization.model import (
    NormalizationProvenance,
    NormalizedCitation,
    NormalizedCitationSupport,
    NormalizedResponse,
    NormalizedSearch,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationSourceObservation,
    CitationSupportAttribution,
    ConsolidatedEntityObservation,
    EntityMention,
    EntityPerception,
    EntityRanking,
    EntityRecommendation,
    RankingRelation,
)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class MetricSnapshotListItem(BaseModel):
    id: UUID
    created_at: datetime
    metric_set: str
    schema_version: str
    calculator: str
    calculator_version: str
    scope_sha256: str
    document_sha256: str
    coverage: MetricCoverage


class MetricSnapshotHistoryResponse(BaseModel):
    items: list[MetricSnapshotListItem]
    next_cursor: str | None = None


class MetricSnapshotDetailResponse(MetricSnapshotListItem):
    consolidated_analyses: list[AnalysisComponentReference]
    entities: list[EntityVisibilityMetrics]


class OverviewSnapshotMetadata(BaseModel):
    id: UUID
    created_at: datetime
    metric_set: str
    schema_version: str
    calculator: str
    calculator_version: str
    scope_sha256: str
    document_sha256: str


class OverviewEntityMetricSummary(EntityVisibilityMetrics):
    canonical_name: str


class DashboardOverviewResponse(BaseModel):
    snapshot: OverviewSnapshotMetadata
    coverage: MetricCoverage
    entities: list[OverviewEntityMetricSummary]


class SnapshotRunListItem(BaseModel):
    run_id: UUID
    consolidated_analysis_id: UUID
    normalization_id: UUID | None
    created_at: datetime
    normalization_status: str
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    query_preview: str
    entity_count: int
    mention_count: int
    recommended_count: int
    ranking_observation_count: int
    citation_support_count: int


class SnapshotRunHistoryResponse(BaseModel):
    items: list[SnapshotRunListItem]
    next_cursor: str | None = None


class CaptureRunMetadataResponse(BaseModel):
    outcome: str
    http_status: int | None
    started_at: datetime
    finished_at: datetime
    elapsed_ms: int | None
    record_sha256: str
    created_at: datetime


class NormalizationReadResponse(BaseModel):
    id: UUID
    schema_version: str
    response: NormalizedResponse | None
    search: NormalizedSearch
    citations: list[NormalizedCitation]
    citation_supports: list[NormalizedCitationSupport]
    provenance: NormalizationProvenance
    document_sha256: str


class AnalysisComponentProvenanceResponse(BaseModel):
    analysis_id: UUID
    analysis_type: str
    document_sha256: str
    analyzer: str
    analyzer_version: str
    judge: str | None
    judge_version: str | None
    provider: str | None
    requested_model: str | None
    reported_model: str | None
    prompt_version: str | None


class RunComponentProvenanceResponse(BaseModel):
    consolidated: AnalysisComponentProvenanceResponse
    entity_mention: AnalysisComponentProvenanceResponse
    recommendation: AnalysisComponentProvenanceResponse
    perception: AnalysisComponentProvenanceResponse
    ranking: AnalysisComponentProvenanceResponse
    citation_attribution: AnalysisComponentProvenanceResponse


class SnapshotRunDetailResponse(BaseModel):
    snapshot_id: UUID
    run_id: UUID
    consolidated_analysis_id: UUID
    normalization_id: UUID | None
    normalization_status: str
    language: str
    text_available: bool
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    query: str
    capture: CaptureRunMetadataResponse
    normalization: NormalizationReadResponse | None
    entities: list[ConsolidatedEntityObservation]
    mentions: list[EntityMention]
    recommendations: list[EntityRecommendation]
    perceptions: list[EntityPerception]
    rankings: list[EntityRanking]
    ranking_relations: list[RankingRelation]
    citations: list[CitationSourceObservation]
    citation_supports: list[CitationSupportAttribution]
    component_provenance: RunComponentProvenanceResponse
