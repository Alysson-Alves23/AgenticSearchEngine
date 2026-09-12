from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent_visibility_analysis.probe_analysis.context_repository import (
    PersistedAnalysisContext,
)
from agent_visibility_analysis.probe_analysis.model import AnalysisContext


class AnalysisContextEntityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_id: UUID
    canonical_name: str = Field(min_length=1, max_length=500)
    aliases: list[str] = Field(default_factory=list, max_length=100)
    domains: list[str] = Field(default_factory=list, max_length=100)


class CreateAnalysisContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["analysis-context/1.0"] = "analysis-context/1.0"
    language: str = Field(default="auto", min_length=1, max_length=35)
    entities: list[AnalysisContextEntityRequest] = Field(
        min_length=1,
        max_length=100,
    )

    @field_validator("entities")
    @classmethod
    def reject_duplicate_entities(
        cls,
        value: list[AnalysisContextEntityRequest],
    ) -> list[AnalysisContextEntityRequest]:
        identifiers = [entity.entity_id for entity in value]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("entities must not contain duplicate entity_id values")
        return value

    def as_context(self) -> AnalysisContext:
        return AnalysisContext.model_validate(self.model_dump(mode="json"))


class AnalysisContextResponse(BaseModel):
    context_id: UUID
    schema_version: str
    context_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def from_persisted(
        cls,
        context: PersistedAnalysisContext,
    ) -> AnalysisContextResponse:
        return cls(
            context_id=context.id,
            schema_version=context.schema_version,
            context_sha256=context.document_sha256,
        )


__all__ = [
    "AnalysisContextEntityRequest",
    "AnalysisContextResponse",
    "CreateAnalysisContextRequest",
]
