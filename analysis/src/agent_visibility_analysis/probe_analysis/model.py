from __future__ import annotations

from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field

from agent_visibility_analysis.normalization.model import NormalizationStatus


class EntityDefinition(BaseModel):
    """An entity and the names that may identify it in response text."""

    entity_id: UUID
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)


class AnalysisContext(BaseModel):
    """The versioned-in-memory set of entities an analyzer should inspect."""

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

    schema_version: str
    run_id: UUID
    normalization_id: UUID | None = None
    normalization_status: NormalizationStatus
    language: str = "auto"
    text_available: bool
    analyzer: str
    analyzer_version: str
    entities: list[EntityMention] = Field(default_factory=list)


EntityMentionAnalysis = ProbeAnalysis


class RecommendationPolarity(str, Enum):
    POSITIVE = "POSITIVE"
    NEGATIVE = "NEGATIVE"


class RecommendationEvidence(BaseModel):
    entity_id: UUID
    polarity: RecommendationPolarity
    mention_start: int = Field(ge=0)
    mention_end: int = Field(ge=0)
    cue_start: int = Field(ge=0)
    cue_end: int = Field(ge=0)
    text_start: int = Field(ge=0)
    text_end: int = Field(ge=0)
    text: str
    rule: str


class EntityRecommendation(BaseModel):
    entity_id: UUID
    explicitly_recommended: bool
    explicitly_discouraged: bool
    evidence: list[RecommendationEvidence] = Field(default_factory=list)


class RecommendationAnalysis(BaseModel):
    run_id: UUID
    normalization_id: UUID | None = None
    language: str
    analyzer: str
    analyzer_version: str
    text_available: bool
    entities: list[EntityRecommendation] = Field(default_factory=list)
