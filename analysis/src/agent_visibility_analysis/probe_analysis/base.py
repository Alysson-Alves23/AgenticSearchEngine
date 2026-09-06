from __future__ import annotations

from typing import Protocol
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    JudgeEntity,
    PerceptionJudgeResult,
    ProbeAnalysis,
    RankingJudgeResult,
    RecommendationJudgeResult,
)


class ProbeAnalyzer(Protocol):
    NAME: str
    VERSION: str

    def analyze(
        self,
        normalized: NormalizedProbe,
        context: AnalysisContext,
        *,
        normalization_id: UUID | None = None,
    ) -> ProbeAnalysis:
        """Produce a deterministic semantic observation for one probe."""


class RecommendationJudge(Protocol):
    NAME: str
    VERSION: str
    PROVIDER: str
    REQUESTED_MODEL: str
    PROMPT_VERSION: str

    def judge(
        self,
        *,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> RecommendationJudgeResult:
        """Classify explicit recommendation evidence for the supplied entities."""


class PerceptionJudge(Protocol):
    NAME: str
    VERSION: str
    PROVIDER: str
    REQUESTED_MODEL: str
    PROMPT_VERSION: str

    def judge(
        self,
        *,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> PerceptionJudgeResult:
        """Extract literal perceptions for the supplied entities."""


class RankingJudge(Protocol):
    NAME: str
    VERSION: str
    PROVIDER: str
    REQUESTED_MODEL: str
    PROMPT_VERSION: str

    def judge(
        self,
        *,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> RankingJudgeResult:
        """Classify explicit relative positions for supplied entities."""
