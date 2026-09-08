from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from agent_visibility_analysis.api.evidence_types import EvidenceType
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
    CitationSupportLocalizationStatus,
    ConsolidatedEntityObservation,
    EntityMention,
    EntityPerception,
    EntityRanking,
    EntityRecommendation,
    PerceptionPolarity,
    RankingEvidence,
    RankingRelation,
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationStrength,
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


class BrandListResponse(BaseModel):
    snapshot_id: UUID
    items: list[OverviewEntityMetricSummary]


class AnalysisEvidenceTrace(BaseModel):
    run_id: UUID
    consolidated_analysis: AnalysisComponentReference
    source_analysis: AnalysisComponentReference


class BrandRunOccurrence(AnalysisEvidenceTrace):
    normalization_id: UUID | None
    normalization_status: str
    mentioned: bool
    recommendation_decision: RecommendationDecision
    ranking_position: int | None
    citation_support_count: int


class BrandRecommendationExample(AnalysisEvidenceTrace):
    decision: RecommendationDecision
    strength: RecommendationStrength
    evidence: RecommendationEvidence


class BrandPerceptionObservation(AnalysisEvidenceTrace):
    polarity: PerceptionPolarity
    start: int
    end: int
    text: str


class BrandRankingObservation(AnalysisEvidenceTrace):
    position: int
    evidence: list[RankingEvidence]


class BrandRankingRelationObservation(AnalysisEvidenceTrace):
    ahead_entity_id: UUID
    behind_entity_id: UUID
    evidence: list[RankingEvidence]


class BrandCitationSupportObservation(AnalysisEvidenceTrace):
    support_index: int
    source_indices: list[int]
    sources: list[CitationSourceObservation]
    localization_status: CitationSupportLocalizationStatus
    start: int | None
    end: int | None
    text: str | None


class BrandDetailResponse(BaseModel):
    snapshot_id: UUID
    brand: OverviewEntityMetricSummary
    run_occurrences: list[BrandRunOccurrence]
    recommendation_examples: list[BrandRecommendationExample]
    perception_observations: list[BrandPerceptionObservation]
    ranking_observations: list[BrandRankingObservation]
    ranking_relations: list[BrandRankingRelationObservation]
    citation_support_observations: list[BrandCitationSupportObservation]


class ComparisonRankingObservation(AnalysisEvidenceTrace):
    ahead_entity_id: UUID
    behind_entity_id: UUID
    evidence: list[RankingEvidence]


class BrandComparisonResponse(BaseModel):
    snapshot_id: UUID
    entities: list[OverviewEntityMetricSummary]
    direct_ranking_observations: list[ComparisonRankingObservation]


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


class EvidenceItemResponse(BaseModel):
    run_id: UUID
    entity_id: UUID | None
    entity_ids: list[UUID]
    evidence_type: EvidenceType
    start: int | None
    end: int | None
    text: str | None
    language: str
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    consolidated_analysis: AnalysisComponentReference
    source_provenance: AnalysisComponentProvenanceResponse
    recommendation_decision: RecommendationDecision | None
    recommendation_strength: RecommendationStrength | None
    polarity: PerceptionPolarity | None
    position: int | None
    ahead_entity_id: UUID | None
    behind_entity_id: UUID | None
    support_index: int | None
    source_indices: list[int]
    sources: list[CitationSourceObservation]
    localization_status: CitationSupportLocalizationStatus | None


class EvidenceHistoryResponse(BaseModel):
    snapshot_id: UUID
    items: list[EvidenceItemResponse]
    next_cursor: str | None = None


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
