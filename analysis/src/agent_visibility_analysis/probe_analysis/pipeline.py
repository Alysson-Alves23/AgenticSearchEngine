from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from typing import ClassVar, Protocol, TypeVar
from uuid import UUID

import orjson
from pydantic import BaseModel, Field, ValidationError, model_validator

from agent_visibility_analysis.normalization.model import NormalizedProbe, ProbeEvidence
from agent_visibility_analysis.normalization.repository import PersistedNormalization
from agent_visibility_analysis.normalization.service import ProbeNormalizationService
from agent_visibility_analysis.probe_analysis.base import (
    PerceptionJudge,
    RankingJudge,
    RecommendationJudge,
)
from agent_visibility_analysis.probe_analysis.citation_attribution import (
    CitationAttributionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.consolidated import (
    ConsolidatedProbeService,
)
from agent_visibility_analysis.probe_analysis.context_repository import (
    PersistedAnalysisContext,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    CitationAttributionAnalysis,
    ConsolidatedProbeSelection,
    EntityMentionAnalysis,
    PerceptionAnalysis,
    RankingAnalysis,
    RecommendationAnalysis,
)
from agent_visibility_analysis.probe_analysis.perception import PerceptionAnalyzer
from agent_visibility_analysis.probe_analysis.ranking import RankingAnalyzer
from agent_visibility_analysis.probe_analysis.recommendation import (
    RecommendationAnalyzer,
)
from agent_visibility_analysis.probe_analysis.repository import (
    AnalysisDocument,
    AnalysisExecutionIdentity,
    PersistedProbeAnalysis,
)


class AnalysisPipelineError(RuntimeError):
    """Base error for a pipeline invocation that cannot be completed safely."""


class AnalysisContextReferenceError(AnalysisPipelineError):
    """The requested immutable context does not exist or its hash differs."""


class ReusableAnalysisInvalid(AnalysisPipelineError):
    """A persisted result matching an execution identity is malformed."""


class ReusableNormalizationInvalid(AnalysisPipelineError):
    """A persisted normalization does not match its versioned lookup key."""


class AnalysisContextReference(BaseModel):
    context_id: UUID
    context_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class AnalysisPipelineProfile(BaseModel):
    """Versioned selection accepted by the complete v1 pipeline."""

    REQUIRED_ANALYZERS: ClassVar[frozenset[str]] = frozenset(
        {
            "entity_mention",
            "recommendation",
            "perception",
            "ranking",
            "citation_attribution",
        }
    )

    schema_version: str = "analysis-profile/1.0"
    analyzers: list[str] = Field(
        default_factory=lambda: sorted(AnalysisPipelineProfile.REQUIRED_ANALYZERS)
    )

    @model_validator(mode="after")
    def validate_complete_v1(self) -> AnalysisPipelineProfile:
        if self.schema_version != "analysis-profile/1.0":
            raise ValueError("Unsupported analysis profile schema_version")
        if len(self.analyzers) != len(set(self.analyzers)):
            raise ValueError("Analysis profile contains duplicate analyzers")
        if set(self.analyzers) != self.REQUIRED_ANALYZERS:
            raise ValueError("The complete v1 analyzer set is required")
        self.analyzers = sorted(self.analyzers)
        return self


class PipelineReuse(BaseModel):
    normalization: bool
    entity_mention: bool
    recommendation: bool
    perception: bool
    ranking: bool
    citation_attribution: bool


class AnalysisPipelineResult(BaseModel):
    run_id: UUID
    normalization_id: UUID
    context_id: UUID
    context_sha256: str
    profile_sha256: str
    entity_mention_analysis_id: UUID
    recommendation_analysis_id: UUID
    perception_analysis_id: UUID
    ranking_analysis_id: UUID
    citation_attribution_analysis_id: UUID
    consolidated_analysis_id: UUID
    reused: PipelineReuse


class CapturePipelineReader(Protocol):
    def get(self, run_id: UUID) -> ProbeEvidence: ...

    def query_text(self, run_id: UUID) -> str: ...


class NormalizationPipelineStore(Protocol):
    def find(
        self,
        run_id: UUID,
        normalizer: str,
        normalizer_version: str,
    ) -> PersistedNormalization | None: ...

    def save(self, normalized: NormalizedProbe) -> UUID: ...


class AnalysisContextStore(Protocol):
    def find(self, context_id: UUID) -> PersistedAnalysisContext | None: ...


class AnalysisPipelineStore(Protocol):
    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None: ...

    def find_first_by_execution(
        self,
        identity: AnalysisExecutionIdentity,
    ) -> PersistedProbeAnalysis | None: ...

    def save(self, analysis_type: str, analysis: AnalysisDocument) -> UUID: ...


AnalysisModel = TypeVar(
    "AnalysisModel",
    EntityMentionAnalysis,
    RecommendationAnalysis,
    PerceptionAnalysis,
    RankingAnalysis,
    CitationAttributionAnalysis,
)


class AnalysisPipeline:
    """Run and persist the complete semantic chain for one captured response."""

    def __init__(
        self,
        *,
        capture: CapturePipelineReader,
        normalizations: NormalizationPipelineStore,
        contexts: AnalysisContextStore,
        analyses: AnalysisPipelineStore,
        recommendation_judge: RecommendationJudge,
        perception_judge: PerceptionJudge,
        ranking_judge: RankingJudge,
        normalization_service: ProbeNormalizationService | None = None,
    ) -> None:
        self._capture = capture
        self._normalizations = normalizations
        self._contexts = contexts
        self._analyses = analyses
        self._normalization_service = (
            normalization_service or ProbeNormalizationService()
        )
        self._mentions = EntityMentionAnalyzer()
        self._recommendation_judge = recommendation_judge
        self._perception_judge = perception_judge
        self._ranking_judge = ranking_judge
        self._recommendation = RecommendationAnalyzer(recommendation_judge)
        self._perception = PerceptionAnalyzer(perception_judge)
        self._ranking = RankingAnalyzer(ranking_judge)
        self._citation = CitationAttributionAnalyzer()
        self._consolidated = ConsolidatedProbeService(analyses)

    def analyze_run(
        self,
        *,
        run_id: UUID,
        context_reference: AnalysisContextReference,
        analysis_profile: AnalysisPipelineProfile,
    ) -> AnalysisPipelineResult:
        context = self._load_context(context_reference)
        evidence = self._capture.get(run_id)
        query = self._capture.query_text(run_id)
        normalization_id, normalized, normalization_reused = (
            self._normalization(evidence)
        )

        mention_id, mentions, mention_reused = self._atomic(
            self._identity(
                normalized=normalized,
                normalization_id=normalization_id,
                context=context,
                analysis_type=EntityMentionAnalysis.ANALYSIS_TYPE,
                analyzer=self._mentions.NAME,
                analyzer_version=self._mentions.VERSION,
            ),
            EntityMentionAnalysis,
            lambda: self._mentions.analyze(
                normalized,
                context,
                normalization_id=normalization_id,
            ),
        )
        recommendation_id, _, recommendation_reused = self._atomic(
            self._judge_identity(
                normalized,
                normalization_id,
                context,
                RecommendationAnalysis.ANALYSIS_TYPE,
                self._recommendation.NAME,
                self._recommendation.VERSION,
                self._recommendation_judge,
            ),
            RecommendationAnalysis,
            lambda: self._recommendation.analyze(
                query,
                normalized,
                mentions,
                normalization_id=normalization_id,
            ),
        )
        perception_id, _, perception_reused = self._atomic(
            self._judge_identity(
                normalized,
                normalization_id,
                context,
                PerceptionAnalysis.ANALYSIS_TYPE,
                self._perception.NAME,
                self._perception.VERSION,
                self._perception_judge,
            ),
            PerceptionAnalysis,
            lambda: self._perception.analyze(
                query,
                normalized,
                mentions,
                normalization_id=normalization_id,
            ),
        )
        ranking_id, _, ranking_reused = self._atomic(
            self._judge_identity(
                normalized,
                normalization_id,
                context,
                RankingAnalysis.ANALYSIS_TYPE,
                self._ranking.NAME,
                self._ranking.VERSION,
                self._ranking_judge,
            ),
            RankingAnalysis,
            lambda: self._ranking.analyze(
                query,
                normalized,
                mentions,
                normalization_id=normalization_id,
            ),
        )
        citation_id, _, citation_reused = self._atomic(
            self._identity(
                normalized=normalized,
                normalization_id=normalization_id,
                context=context,
                analysis_type=CitationAttributionAnalysis.ANALYSIS_TYPE,
                analyzer=self._citation.NAME,
                analyzer_version=self._citation.VERSION,
            ),
            CitationAttributionAnalysis,
            lambda: self._citation.analyze(
                normalized,
                mentions,
                normalization_id=normalization_id,
            ),
        )

        selection = ConsolidatedProbeSelection(
            entity_mention_analysis_id=mention_id,
            recommendation_analysis_id=recommendation_id,
            perception_analysis_id=perception_id,
            ranking_analysis_id=ranking_id,
            citation_attribution_analysis_id=citation_id,
        )
        consolidated_id = self._consolidated.consolidate_and_persist(selection)
        return AnalysisPipelineResult(
            run_id=run_id,
            normalization_id=normalization_id,
            context_id=context_reference.context_id,
            context_sha256=context_reference.context_sha256,
            profile_sha256=self.profile_sha256(analysis_profile),
            entity_mention_analysis_id=mention_id,
            recommendation_analysis_id=recommendation_id,
            perception_analysis_id=perception_id,
            ranking_analysis_id=ranking_id,
            citation_attribution_analysis_id=citation_id,
            consolidated_analysis_id=consolidated_id,
            reused=PipelineReuse(
                normalization=normalization_reused,
                entity_mention=mention_reused,
                recommendation=recommendation_reused,
                perception=perception_reused,
                ranking=ranking_reused,
                citation_attribution=citation_reused,
            ),
        )

    def _load_context(
        self,
        reference: AnalysisContextReference,
    ) -> AnalysisContext:
        persisted = self._contexts.find(reference.context_id)
        if persisted is None:
            raise AnalysisContextReferenceError(
                f"Analysis context does not exist: {reference.context_id}"
            )
        if persisted.document_sha256 != reference.context_sha256:
            raise AnalysisContextReferenceError(
                "Analysis context hash does not match the requested reference"
            )
        return persisted.as_analysis_context()

    def _normalization(
        self,
        evidence: ProbeEvidence,
    ) -> tuple[UUID, NormalizedProbe, bool]:
        normalizer, normalizer_version = (
            self._normalization_service.normalizer_identity(evidence)
        )
        persisted = self._normalizations.find(
            evidence.run_id,
            normalizer,
            normalizer_version,
        )
        if persisted is not None:
            normalized = persisted.as_normalized_probe()
            self._validate_normalization_identity(
                normalized,
                evidence.run_id,
                normalizer,
                normalizer_version,
            )
            return persisted.id, normalized, True

        normalized = self._normalization_service.normalize(evidence)
        self._validate_normalization_identity(
            normalized,
            evidence.run_id,
            normalizer,
            normalizer_version,
        )
        normalization_id = self._normalizations.save(normalized)
        return normalization_id, normalized, False

    @staticmethod
    def _validate_normalization_identity(
        normalized: NormalizedProbe,
        run_id: UUID,
        normalizer: str,
        normalizer_version: str,
    ) -> None:
        actual = (
            normalized.run_id,
            normalized.provenance.normalizer,
            normalized.provenance.normalizer_version,
        )
        expected = (run_id, normalizer, normalizer_version)
        if actual != expected:
            raise ReusableNormalizationInvalid(
                "Normalized document differs from its versioned lookup identity"
            )

    def _atomic(
        self,
        identity: AnalysisExecutionIdentity,
        model_type: type[AnalysisModel],
        create: Callable[[], AnalysisModel],
    ) -> tuple[UUID, AnalysisModel, bool]:
        persisted = self._analyses.find_first_by_execution(identity)
        if persisted is not None:
            if persisted.analysis_type != identity.analysis_type:
                raise ReusableAnalysisInvalid(
                    "Persisted analysis type differs from its execution identity"
                )
            try:
                document = model_type.model_validate(persisted.document)
            except ValidationError as exc:
                raise ReusableAnalysisInvalid(
                    f"Persisted {identity.analysis_type} document is invalid"
                ) from exc
            return persisted.id, document, True

        document = create()
        actual_identity = AnalysisExecutionIdentity.from_analysis(
            identity.analysis_type,
            document,
        )
        if actual_identity != identity:
            raise ReusableAnalysisInvalid(
                f"Produced {identity.analysis_type} identity differs from profile"
            )
        analysis_id = self._analyses.save(identity.analysis_type, document)
        return analysis_id, document, False

    @staticmethod
    def _identity(
        *,
        normalized: NormalizedProbe,
        normalization_id: UUID,
        context: AnalysisContext,
        analysis_type: str,
        analyzer: str,
        analyzer_version: str,
    ) -> AnalysisExecutionIdentity:
        return AnalysisExecutionIdentity(
            run_id=normalized.run_id,
            normalization_id=normalization_id,
            context_sha256=context.context_sha256,
            analysis_type=analysis_type,
            schema_version=normalized.schema_version,
            analyzer=analyzer,
            analyzer_version=analyzer_version,
        )

    @classmethod
    def _judge_identity(
        cls,
        normalized: NormalizedProbe,
        normalization_id: UUID,
        context: AnalysisContext,
        analysis_type: str,
        analyzer: str,
        analyzer_version: str,
        judge: RecommendationJudge | PerceptionJudge | RankingJudge,
    ) -> AnalysisExecutionIdentity:
        base = cls._identity(
            normalized=normalized,
            normalization_id=normalization_id,
            context=context,
            analysis_type=analysis_type,
            analyzer=analyzer,
            analyzer_version=analyzer_version,
        )
        return replace(
            base,
            judge=judge.NAME,
            judge_version=judge.VERSION,
            provider=judge.PROVIDER,
            requested_model=judge.REQUESTED_MODEL,
            prompt_version=judge.PROMPT_VERSION,
        )

    def profile_sha256(self, profile: AnalysisPipelineProfile) -> str:
        """Hash the requested profile together with concrete component versions."""
        resolved = {
            "profile": {
                "schema_version": profile.schema_version,
                "analyzers": sorted(profile.analyzers),
            },
            "components": [
                self._component(self._mentions.NAME, self._mentions.VERSION),
                self._component(
                    self._recommendation.NAME,
                    self._recommendation.VERSION,
                    self._recommendation_judge,
                ),
                self._component(
                    self._perception.NAME,
                    self._perception.VERSION,
                    self._perception_judge,
                ),
                self._component(
                    self._ranking.NAME,
                    self._ranking.VERSION,
                    self._ranking_judge,
                ),
                self._component(self._citation.NAME, self._citation.VERSION),
            ],
        }
        return sha256(
            orjson.dumps(resolved, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()

    @staticmethod
    def _component(
        analyzer: str,
        analyzer_version: str,
        judge: RecommendationJudge | PerceptionJudge | RankingJudge | None = None,
    ) -> dict[str, str | None]:
        return {
            "analyzer": analyzer,
            "analyzer_version": analyzer_version,
            "judge": judge.NAME if judge is not None else None,
            "judge_version": judge.VERSION if judge is not None else None,
            "provider": judge.PROVIDER if judge is not None else None,
            "requested_model": judge.REQUESTED_MODEL if judge is not None else None,
            "prompt_version": judge.PROMPT_VERSION if judge is not None else None,
        }


__all__ = [
    "AnalysisContextReference",
    "AnalysisContextReferenceError",
    "AnalysisPipeline",
    "AnalysisPipelineError",
    "AnalysisPipelineProfile",
    "AnalysisPipelineResult",
    "PipelineReuse",
    "ReusableAnalysisInvalid",
    "ReusableNormalizationInvalid",
]
