from __future__ import annotations

from hashlib import sha256
from typing import ClassVar
from uuid import UUID

import orjson
from pydantic import BaseModel, Field, model_validator

from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
)


class MetricScope(BaseModel):
    """Explicit consolidated documents included in one metric calculation."""

    consolidated_analysis_ids: list[UUID] = Field(default_factory=list)

    @model_validator(mode="after")
    def reject_duplicate_ids(self) -> MetricScope:
        if len(self.consolidated_analysis_ids) != len(
            set(self.consolidated_analysis_ids)
        ):
            raise ValueError(
                "MetricScope must not contain duplicate consolidated IDs"
            )
        return self


class MetricValue(BaseModel):
    """A ratio with its auditable numerator and denominator."""

    numerator: int = Field(ge=0)
    denominator: int = Field(ge=0)
    value: float | None

    @model_validator(mode="after")
    def validate_ratio(self) -> MetricValue:
        if self.numerator > self.denominator:
            raise ValueError("Metric numerator cannot exceed denominator")
        if self.denominator == 0 and self.value is not None:
            raise ValueError("Metric value must be null when denominator is zero")
        if self.denominator > 0 and self.value is None:
            raise ValueError("Metric value is required when denominator is nonzero")
        if self.denominator > 0 and self.value != (
            self.numerator / self.denominator
        ):
            raise ValueError(
                "Metric value must equal numerator divided by denominator"
            )
        return self


class CompetitiveWinRate(BaseModel):
    """Per-entity wins, losses and directly observed comparisons."""

    wins: int = Field(ge=0)
    losses: int = Field(ge=0)
    comparisons: int = Field(ge=0)
    value: float | None

    @model_validator(mode="after")
    def validate_comparisons(self) -> CompetitiveWinRate:
        if self.comparisons != self.wins + self.losses:
            raise ValueError("comparisons must equal wins plus losses")
        if self.comparisons == 0 and self.value is not None:
            raise ValueError(
                "Competitive win rate must be null without comparisons"
            )
        if self.comparisons > 0 and self.value is None:
            raise ValueError(
                "Competitive win rate value is required with comparisons"
            )
        if self.comparisons > 0 and self.value != (
            self.wins / self.comparisons
        ):
            raise ValueError(
                "Competitive win rate value must equal wins divided by "
                "comparisons"
            )
        return self


class MetricExclusions(BaseModel):
    """Mutually exclusive reasons why selected probes were not eligible."""

    no_response: int = Field(default=0, ge=0)
    parse_error: int = Field(default=0, ge=0)
    unsupported: int = Field(default=0, ge=0)
    text_unavailable: int = Field(default=0, ge=0)

    @property
    def total(self) -> int:
        return (
            self.no_response
            + self.parse_error
            + self.unsupported
            + self.text_unavailable
        )


class MetricCoverage(BaseModel):
    """Global selected/eligible/excluded population accounting."""

    selected_probe_count: int = Field(ge=0)
    eligible_probe_count: int = Field(ge=0)
    excluded_probe_count: int = Field(ge=0)
    exclusions: MetricExclusions

    @model_validator(mode="after")
    def validate_population(self) -> MetricCoverage:
        if self.selected_probe_count != (
            self.eligible_probe_count + self.excluded_probe_count
        ):
            raise ValueError(
                "selected probes must equal eligible plus excluded probes"
            )
        if self.excluded_probe_count != self.exclusions.total:
            raise ValueError(
                "excluded probes must equal the sum of exclusion reasons"
            )
        return self


class EntityVisibilityMetrics(BaseModel):
    """The six v1 metrics for one monitored entity."""

    entity_id: UUID
    eligible_probe_count: int = Field(ge=0)
    mention_share: MetricValue
    recommendation_share: MetricValue
    top_1_share: MetricValue
    top_3_share: MetricValue
    citation_share: MetricValue
    competitive_win_rate: CompetitiveWinRate


class MetricSnapshot(BaseModel):
    """Auditable aggregate over an explicit set of consolidated probes."""

    METRIC_SET: ClassVar[str] = "visibility"
    SCHEMA_VERSION: ClassVar[str] = "1.0"

    metric_set: str
    schema_version: str
    calculator: str
    calculator_version: str
    scope_sha256: str
    consolidated_analyses: list[AnalysisComponentReference] = Field(
        default_factory=list
    )
    coverage: MetricCoverage
    entities: list[EntityVisibilityMetrics] = Field(default_factory=list)

    @model_validator(mode="after")
    def reject_duplicate_sources(self) -> MetricSnapshot:
        ids = [source.analysis_id for source in self.consolidated_analyses]
        if len(ids) != len(set(ids)):
            raise ValueError(
                "MetricSnapshot must not contain duplicate consolidated IDs"
            )
        if any(
            source.analysis_type != "consolidated_probe"
            for source in self.consolidated_analyses
        ):
            raise ValueError(
                "MetricSnapshot sources must be consolidated_probe analyses"
            )
        expected_scope_sha256 = scope_sha256(
            self.consolidated_analyses,
            calculator=self.calculator,
            calculator_version=self.calculator_version,
            schema_version=self.schema_version,
        )
        if self.scope_sha256 != expected_scope_sha256:
            raise ValueError(
                "MetricSnapshot scope_sha256 does not match its identity"
            )
        return self


def canonical_document_sha256(document: BaseModel) -> str:
    """Hash one Pydantic document using the repository's canonical JSON form."""

    payload = orjson.dumps(
        document.model_dump(mode="json"),
        option=orjson.OPT_SORT_KEYS,
    )
    return sha256(payload).hexdigest()


def scope_sha256(
    references: list[AnalysisComponentReference],
    *,
    calculator: str,
    calculator_version: str,
    schema_version: str,
) -> str:
    """Hash the canonical source references and calculator identity."""

    payload = {
        "calculator": calculator,
        "calculator_version": calculator_version,
        "schema_version": schema_version,
        "consolidated_analyses": [
            reference.model_dump(mode="json")
            for reference in sorted(
                references,
                key=lambda reference: str(reference.analysis_id),
            )
        ],
    }
    return sha256(
        orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)
    ).hexdigest()


__all__ = [
    "CompetitiveWinRate",
    "EntityVisibilityMetrics",
    "MetricCoverage",
    "MetricExclusions",
    "MetricScope",
    "MetricSnapshot",
    "MetricValue",
    "canonical_document_sha256",
    "scope_sha256",
]
