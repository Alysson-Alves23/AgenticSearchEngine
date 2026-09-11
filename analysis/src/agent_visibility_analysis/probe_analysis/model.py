from __future__ import annotations

from enum import Enum
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from agent_visibility_analysis.normalization.model import NormalizationStatus


class EntityDefinition(BaseModel):
    """An entity and the names that may identify it in response text."""

    entity_id: UUID
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)


class AnalysisContext(BaseModel):
    """The versioned-in-memory set of entities an analyzer should inspect."""

    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    schema_version: str = "analysis-context/1.0"
    language: str = "auto"
    entities: list[EntityDefinition] = Field(default_factory=list)


class MentionSpan(BaseModel):
    """An observed alias span using Python's start-inclusive/end-exclusive indexes."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str


class EntityMention(BaseModel):
    entity_id: UUID
    canonical_name: str
    mentioned: bool
    mentions: list[MentionSpan] = Field(default_factory=list)


class ProbeAnalysis(BaseModel):
    """Auditable, per-normalization semantic observations."""

    ANALYSIS_TYPE: ClassVar[str] = "entity_mention"

    schema_version: str
    run_id: UUID
    normalization_id: UUID | None = None
    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    normalization_status: NormalizationStatus
    language: str = "auto"
    text_available: bool
    analyzer: str
    analyzer_version: str
    entities: list[EntityMention] = Field(default_factory=list)


EntityMentionAnalysis = ProbeAnalysis


class RecommendationDecision(str, Enum):
    RECOMMENDED = "RECOMMENDED"
    DISCOURAGED = "DISCOURAGED"
    NEUTRAL = "NEUTRAL"
    UNCERTAIN = "UNCERTAIN"


class RecommendationStrength(str, Enum):
    PRIMARY = "PRIMARY"
    ALTERNATIVE = "ALTERNATIVE"
    NONE = "NONE"


class RecommendationEvidence(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str


class JudgeEntity(BaseModel):
    entity_id: UUID
    canonical_name: str
    mentions: list[MentionSpan] = Field(default_factory=list)


class RecommendationJudgeDecision(BaseModel):
    entity_id: UUID
    decision: RecommendationDecision
    strength: RecommendationStrength
    evidence: list[RecommendationEvidence] = Field(default_factory=list)


class JudgeExecutionMetadata(BaseModel):
    provider: str
    requested_model: str
    reported_model: str | None = None
    prompt_version: str


class RecommendationJudgeResult(BaseModel):
    decisions: list[RecommendationJudgeDecision] = Field(default_factory=list)
    execution: JudgeExecutionMetadata


class RecommendationJudgeRawDecision(BaseModel):
    """Provider response shape before literal evidence localization."""

    model_config = ConfigDict(extra="forbid")

    entity_id: UUID
    decision: RecommendationDecision
    strength: RecommendationStrength
    evidence_text: str


class RecommendationJudgeStructuredOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[RecommendationJudgeRawDecision] = Field(default_factory=list)


class EntityRecommendation(BaseModel):
    entity_id: UUID
    decision: RecommendationDecision
    strength: RecommendationStrength
    explicitly_recommended: bool
    explicitly_discouraged: bool
    evidence: list[RecommendationEvidence] = Field(default_factory=list)


class RecommendationAnalysis(BaseModel):
    ANALYSIS_TYPE: ClassVar[str] = "recommendation"

    run_id: UUID
    normalization_id: UUID | None = None
    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    schema_version: str
    normalization_status: NormalizationStatus
    language: str
    analyzer: str
    analyzer_version: str
    judge: str
    judge_version: str
    provider: str
    requested_model: str
    reported_model: str | None = None
    prompt_version: str
    text_available: bool
    entities: list[EntityRecommendation] = Field(default_factory=list)


class PerceptionPolarity(str, Enum):
    POSITIVE = "POSITIVE"
    NEGATIVE = "NEGATIVE"
    MIXED = "MIXED"
    NEUTRAL = "NEUTRAL"


class PerceptionEvidence(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str
    polarity: PerceptionPolarity


class EntityPerception(BaseModel):
    entity_id: UUID
    perceptions: list[PerceptionEvidence] = Field(default_factory=list)


class PerceptionJudgeRawEvidence(BaseModel):
    """Provider response shape before literal evidence localization."""

    model_config = ConfigDict(extra="forbid")

    polarity: PerceptionPolarity
    evidence_text: str


class PerceptionJudgeRawEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_id: UUID
    perceptions: list[PerceptionJudgeRawEvidence] = Field(default_factory=list)


class PerceptionJudgeStructuredOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: list[PerceptionJudgeRawEntity] = Field(default_factory=list)


class PerceptionJudgeResult(BaseModel):
    entities: list[EntityPerception] = Field(default_factory=list)
    execution: JudgeExecutionMetadata


class PerceptionAnalysis(BaseModel):
    ANALYSIS_TYPE: ClassVar[str] = "perception"

    run_id: UUID
    normalization_id: UUID | None = None
    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    schema_version: str
    normalization_status: NormalizationStatus
    language: str
    analyzer: str
    analyzer_version: str
    judge: str
    judge_version: str
    provider: str
    requested_model: str
    reported_model: str | None = None
    prompt_version: str
    text_available: bool
    entities: list[EntityPerception] = Field(default_factory=list)


class RankingEvidence(BaseModel):
    """Literal response span supporting an explicit ranking observation."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str


class RankingJudgeDecision(BaseModel):
    """One position observation returned by a ranking judge."""

    entity_id: UUID
    position: int | None = Field(default=None, gt=0)
    evidence: list[RankingEvidence] = Field(default_factory=list)


class RankingRelation(BaseModel):
    """An explicit partial-order observation between two entities."""

    ahead_entity_id: UUID
    behind_entity_id: UUID
    evidence: list[RankingEvidence] = Field(default_factory=list)


class RankingJudgeResult(BaseModel):
    decisions: list[RankingJudgeDecision] = Field(default_factory=list)
    relations: list[RankingRelation] = Field(default_factory=list)
    execution: JudgeExecutionMetadata


class EntityRanking(BaseModel):
    entity_id: UUID
    position: int | None = Field(default=None, gt=0)
    explicitly_ranked: bool
    evidence: list[RankingEvidence] = Field(default_factory=list)


class RankingAnalysis(BaseModel):
    ANALYSIS_TYPE: ClassVar[str] = "ranking"

    run_id: UUID
    normalization_id: UUID | None = None
    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    schema_version: str
    normalization_status: NormalizationStatus
    language: str
    analyzer: str
    analyzer_version: str
    judge: str
    judge_version: str
    provider: str
    requested_model: str
    reported_model: str | None = None
    prompt_version: str
    text_available: bool
    entities: list[EntityRanking] = Field(default_factory=list)
    relations: list[RankingRelation] = Field(default_factory=list)


class RankingJudgeRawDecision(BaseModel):
    """Provider response shape before literal evidence localization."""

    model_config = ConfigDict(extra="forbid")

    entity_id: UUID
    position: int | None = Field(default=None, gt=0)
    evidence_text: str


class RankingJudgeRawRelation(BaseModel):
    """Provider response shape for a partial ranking relation."""

    model_config = ConfigDict(extra="forbid")

    ahead_entity_id: UUID
    behind_entity_id: UUID
    evidence_text: str


class RankingJudgeStructuredOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[RankingJudgeRawDecision] = Field(default_factory=list)
    relations: list[RankingJudgeRawRelation] = Field(default_factory=list)


class CitationSupportLocalizationStatus(str, Enum):
    PROVIDED_SPAN = "PROVIDED_SPAN"
    LOCATED_FROM_TEXT = "LOCATED_FROM_TEXT"
    UNLOCATABLE = "UNLOCATABLE"


class CitationSourceObservation(BaseModel):
    source_index: int
    url: str
    title: str | None = None


class CitationSupportAttribution(BaseModel):
    support_index: int = Field(ge=0)
    source_indices: list[int] = Field(default_factory=list)
    localization_status: CitationSupportLocalizationStatus
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    text: str | None = None
    entity_ids: list[UUID] = Field(default_factory=list)


class CitationAttributionAnalysis(BaseModel):
    ANALYSIS_TYPE: ClassVar[str] = "citation_attribution"

    run_id: UUID
    normalization_id: UUID | None = None
    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    schema_version: str
    normalization_status: NormalizationStatus
    language: str
    text_available: bool
    analyzer: str
    analyzer_version: str
    citations: list[CitationSourceObservation] = Field(default_factory=list)
    supports: list[CitationSupportAttribution] = Field(default_factory=list)


class ConsolidatedProbeSelection(BaseModel):
    """The exact atomic analysis documents selected for one composition."""

    entity_mention_analysis_id: UUID
    recommendation_analysis_id: UUID
    perception_analysis_id: UUID
    ranking_analysis_id: UUID
    citation_attribution_analysis_id: UUID


class AnalysisComponentReference(BaseModel):
    """The persisted identity of one atomic document used in a composition."""

    analysis_id: UUID
    analysis_type: str
    document_sha256: str


class ConsolidatedProbeSources(BaseModel):
    """References to the five exact documents used by a consolidated view."""

    entity_mention: AnalysisComponentReference
    recommendation: AnalysisComponentReference
    perception: AnalysisComponentReference
    ranking: AnalysisComponentReference
    citation_attribution: AnalysisComponentReference


class ConsolidatedEntityObservation(BaseModel):
    """Atomic observations joined by entity_id without reinterpretation."""

    entity_id: UUID
    mention: EntityMention
    recommendation: EntityRecommendation
    perception: EntityPerception
    ranking: EntityRanking
    citation_support_indices: list[int] = Field(default_factory=list)


class ConsolidatedProbeAnalysis(BaseModel):
    """Versioned composition of all semantic analyses for one probe."""

    ANALYSIS_TYPE: ClassVar[str] = "consolidated_probe"

    run_id: UUID
    normalization_id: UUID | None = None
    context_id: UUID | None = None
    context_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    schema_version: str
    normalization_status: NormalizationStatus
    language: str
    text_available: bool
    analyzer: str
    analyzer_version: str
    sources: ConsolidatedProbeSources
    entities: list[ConsolidatedEntityObservation] = Field(default_factory=list)
    ranking_relations: list[RankingRelation] = Field(default_factory=list)
    citations: list[CitationSourceObservation] = Field(default_factory=list)
    citation_supports: list[CitationSupportAttribution] = Field(default_factory=list)
