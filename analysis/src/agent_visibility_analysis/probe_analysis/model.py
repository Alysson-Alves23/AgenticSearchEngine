from __future__ import annotations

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
    text_available: bool
    analyzer: str
    analyzer_version: str
    entities: list[EntityMention] = Field(default_factory=list)

