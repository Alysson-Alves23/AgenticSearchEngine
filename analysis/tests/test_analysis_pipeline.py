from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import orjson
import pytest
from pydantic import ValidationError

from agent_visibility_analysis.normalization.model import (
    NormalizedCitation,
    NormalizedCitationSupport,
    NormalizedResponse,
    NormalizedSearch,
    ProbeEvidence,
    ProviderNormalizationResult,
)
from agent_visibility_analysis.normalization.registry import NormalizerRegistry
from agent_visibility_analysis.normalization.repository import PersistedNormalization
from agent_visibility_analysis.normalization.service import ProbeNormalizationService
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
    PersistedAnalysisContext,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    EntityPerception,
    JudgeExecutionMetadata,
    PerceptionEvidence,
    PerceptionJudgeResult,
    PerceptionPolarity,
    RankingEvidence,
    RankingJudgeDecision,
    RankingJudgeResult,
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationJudgeDecision,
    RecommendationJudgeResult,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.perception import FakePerceptionJudge
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisContextReferenceError,
    AnalysisPipeline,
    AnalysisPipelineProfile,
    ReusableNormalizationInvalid,
)
from agent_visibility_analysis.probe_analysis.ranking import FakeRankingJudge
from agent_visibility_analysis.probe_analysis.recommendation import (
    FakeRecommendationJudge,
)
from agent_visibility_analysis.probe_analysis.repository import (
    AnalysisDocument,
    AnalysisExecutionIdentity,
    PersistedProbeAnalysis,
)

RUN_ID = UUID("10000000-0000-0000-0000-000000000001")
CONTEXT_ID = UUID("20000000-0000-0000-0000-000000000001")
ENTITY_ID = UUID("30000000-0000-0000-0000-000000000001")
QUERY = "Qual CRM devo escolher?"
RESPONSE = "Para este cenário eu escolheria HubSpot como primeira opção."


class _Normalizer:
    NAME = "test-normalizer"
    VERSION = "1.0.0"

    def normalize_response(self, payload: dict[str, Any]) -> ProviderNormalizationResult:
        response_text = str(payload["text"])
        return ProviderNormalizationResult(
            response=NormalizedResponse(text=response_text),
            citations=[
                NormalizedCitation(
                    source_index=0,
                    url="https://hubspot.com/crm",
                    title="HubSpot CRM",
                )
            ],
            citation_supports=[
                NormalizedCitationSupport(
                    start_index=0,
                    end_index=len(response_text),
                    text=response_text,
                    source_indices=[0],
                )
            ],
            search=NormalizedSearch(observed=True, queries=[QUERY]),
            reported_model="test-reported-model",
        )


class _Capture:
    def __init__(self, response: str = RESPONSE) -> None:
        self.response = response
        self.query_calls = 0

    def get(self, run_id: UUID) -> ProbeEvidence:
        return ProbeEvidence(
            run_id=run_id,
            provider="test",
            surface="generate",
            requested_model="test-requested-model",
            reported_model=None,
            response_artifact_id=uuid4(),
            response_sha256="a" * 64,
            response_body=orjson.dumps({"text": self.response}),
            outcome="RESPONSE",
        )

    def query_text(self, run_id: UUID) -> str:
        assert run_id == RUN_ID
        self.query_calls += 1
        return QUERY


class _NormalizationStore:
    def __init__(self) -> None:
        self.persisted: PersistedNormalization | None = None

    def find(
        self,
        run_id: UUID,
        normalizer: str,
        normalizer_version: str,
    ) -> PersistedNormalization | None:
        value = self.persisted
        if value is None:
            return None
        if (
            value.run_id,
            value.normalizer,
            value.normalizer_version,
        ) != (run_id, normalizer, normalizer_version):
            return None
        return value

    def save(self, normalized: Any) -> UUID:
        document = normalized.model_dump(mode="json")
        document_sha256 = sha256(
            orjson.dumps(document, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()
        if self.persisted is None:
            self.persisted = PersistedNormalization(
                id=uuid4(),
                run_id=normalized.run_id,
                normalizer=normalized.provenance.normalizer,
                normalizer_version=normalized.provenance.normalizer_version,
                document=document,
                normalized_sha256=document_sha256,
                created_at=datetime.now(UTC),
            )
        return self.persisted.id


class _ContextStore:
    def __init__(self, persisted: PersistedAnalysisContext) -> None:
        self.persisted = persisted

    def find(self, context_id: UUID) -> PersistedAnalysisContext | None:
        return self.persisted if context_id == self.persisted.id else None


class _AnalysisStore:
    def __init__(self) -> None:
        self.documents: dict[UUID, PersistedProbeAnalysis] = {}
        self.by_execution: dict[str, list[UUID]] = {}
        self.by_exact_document: dict[tuple[str, str], UUID] = {}

    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None:
        return self.documents.get(analysis_id)

    def find_first_by_execution(
        self,
        identity: AnalysisExecutionIdentity,
    ) -> PersistedProbeAnalysis | None:
        ids = self.by_execution.get(identity.key(), [])
        return self.documents[ids[0]] if ids else None

    def save(self, analysis_type: str, analysis: AnalysisDocument) -> UUID:
        document = analysis.model_dump(mode="json")
        document_sha256 = sha256(
            orjson.dumps(document, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()
        identity = AnalysisExecutionIdentity.from_analysis(analysis_type, analysis)
        exact_key = (identity.key(), document_sha256)
        existing = self.by_exact_document.get(exact_key)
        if existing is not None:
            return existing

        analysis_id = uuid4()
        persisted = PersistedProbeAnalysis(
            id=analysis_id,
            run_id=analysis.run_id,
            normalization_id=analysis.normalization_id,
            context_id=analysis.context_id,
            context_sha256=analysis.context_sha256,
            analysis_type=analysis_type,
            schema_version=analysis.schema_version,
            normalization_status=analysis.normalization_status.value,
            analyzer=analysis.analyzer,
            analyzer_version=analysis.analyzer_version,
            judge=getattr(analysis, "judge", None),
            judge_version=getattr(analysis, "judge_version", None),
            provider=getattr(analysis, "provider", None),
            requested_model=getattr(analysis, "requested_model", None),
            reported_model=getattr(analysis, "reported_model", None),
            prompt_version=getattr(analysis, "prompt_version", None),
            execution_key=identity.key(),
            document=document,
            document_sha256=document_sha256,
            created_at=datetime.now(UTC),
        )
        self.documents[analysis_id] = persisted
        self.by_execution.setdefault(identity.key(), []).append(analysis_id)
        self.by_exact_document[exact_key] = analysis_id
        return analysis_id


def _context() -> PersistedAnalysisContext:
    context = AnalysisContext(
        language="pt-BR",
        entities=[
            EntityDefinition(
                entity_id=ENTITY_ID,
                canonical_name="HubSpot",
                aliases=["HubSpot CRM"],
                domains=["hubspot.com"],
            )
        ],
    )
    document = AnalysisContextRepository.document(context)
    document_sha256 = AnalysisContextRepository.document_sha256(document)
    return PersistedAnalysisContext(
        id=CONTEXT_ID,
        schema_version=context.schema_version,
        document=document,
        document_sha256=document_sha256,
        created_at=datetime.now(UTC),
    )


def _execution(prompt_version: str) -> JudgeExecutionMetadata:
    return JudgeExecutionMetadata(
        provider="fake",
        requested_model="fake-model",
        reported_model="fake-reported-model",
        prompt_version=prompt_version,
    )


def _pipeline(response: str = RESPONSE) -> tuple[
    AnalysisPipeline,
    _Capture,
    _NormalizationStore,
    _AnalysisStore,
    FakeRecommendationJudge,
    FakePerceptionJudge,
    FakeRankingJudge,
    PersistedAnalysisContext,
]:
    capture = _Capture(response)
    normalizations = _NormalizationStore()
    analyses = _AnalysisStore()
    persisted_context = _context()

    def recommendation(*_: Any) -> RecommendationJudgeResult:
        return RecommendationJudgeResult(
            decisions=[
                RecommendationJudgeDecision(
                    entity_id=ENTITY_ID,
                    decision=RecommendationDecision.RECOMMENDED,
                    strength=RecommendationStrength.PRIMARY,
                    evidence=[
                        RecommendationEvidence(
                            start=0,
                            end=len(response),
                            text=response,
                        )
                    ],
                )
            ],
            execution=_execution("fake-prompt-1.0.0"),
        )

    def perception(*_: Any) -> PerceptionJudgeResult:
        return PerceptionJudgeResult(
            entities=[
                EntityPerception(
                    entity_id=ENTITY_ID,
                    perceptions=[
                        PerceptionEvidence(
                            start=0,
                            end=len(response),
                            text=response,
                            polarity=PerceptionPolarity.POSITIVE,
                        )
                    ],
                )
            ],
            execution=_execution("fake-perception-prompt-1.0.0"),
        )

    def ranking(*_: Any) -> RankingJudgeResult:
        return RankingJudgeResult(
            decisions=[
                RankingJudgeDecision(
                    entity_id=ENTITY_ID,
                    position=1,
                    evidence=[
                        RankingEvidence(
                            start=0,
                            end=len(response),
                            text=response,
                        )
                    ],
                )
            ],
            execution=_execution("fake-ranking-prompt-1.0.0"),
        )

    recommendation_judge = FakeRecommendationJudge(recommendation)
    perception_judge = FakePerceptionJudge(perception)
    ranking_judge = FakeRankingJudge(ranking)
    service = ProbeNormalizationService(
        NormalizerRegistry([("test", "generate", _Normalizer())])
    )
    pipeline = AnalysisPipeline(
        capture=capture,
        normalizations=normalizations,
        contexts=_ContextStore(persisted_context),
        analyses=analyses,
        recommendation_judge=recommendation_judge,
        perception_judge=perception_judge,
        ranking_judge=ranking_judge,
        normalization_service=service,
    )
    return (
        pipeline,
        capture,
        normalizations,
        analyses,
        recommendation_judge,
        perception_judge,
        ranking_judge,
        persisted_context,
    )


def test_pipeline_builds_exact_chain_and_reuses_paid_results() -> None:
    (
        pipeline,
        capture,
        _,
        analyses,
        recommendation,
        perception,
        ranking,
        context,
    ) = _pipeline()
    reference = AnalysisContextReference(
        context_id=context.id,
        context_sha256=context.document_sha256,
    )
    profile = AnalysisPipelineProfile()

    first = pipeline.analyze_run(
        run_id=RUN_ID,
        context_reference=reference,
        analysis_profile=profile,
    )
    second = pipeline.analyze_run(
        run_id=RUN_ID,
        context_reference=reference,
        analysis_profile=profile,
    )

    assert len(analyses.documents) == 6
    assert len(recommendation.calls) == 1
    assert len(perception.calls) == 1
    assert len(ranking.calls) == 1
    assert recommendation.calls[0][0] == QUERY
    assert perception.calls[0][0] == QUERY
    assert ranking.calls[0][0] == QUERY
    assert capture.query_calls == 2
    assert not any(first.reused.model_dump().values())
    assert all(second.reused.model_dump().values())
    assert second.normalization_id == first.normalization_id
    assert second.entity_mention_analysis_id == first.entity_mention_analysis_id
    assert second.recommendation_analysis_id == first.recommendation_analysis_id
    assert second.perception_analysis_id == first.perception_analysis_id
    assert second.ranking_analysis_id == first.ranking_analysis_id
    assert (
        second.citation_attribution_analysis_id
        == first.citation_attribution_analysis_id
    )
    assert second.consolidated_analysis_id == first.consolidated_analysis_id
    assert second.profile_sha256 == first.profile_sha256

    consolidated = analyses.find(first.consolidated_analysis_id)
    assert consolidated is not None
    sources = consolidated.document["sources"]
    assert sources["entity_mention"]["analysis_id"] == str(
        first.entity_mention_analysis_id
    )
    assert sources["recommendation"]["analysis_id"] == str(
        first.recommendation_analysis_id
    )


def test_pipeline_does_not_call_judges_without_mentions() -> None:
    pipeline, _, _, _, recommendation, perception, ranking, context = _pipeline(
        "Nenhuma ferramenta específica foi citada."
    )

    result = pipeline.analyze_run(
        run_id=RUN_ID,
        context_reference=AnalysisContextReference(
            context_id=context.id,
            context_sha256=context.document_sha256,
        ),
        analysis_profile=AnalysisPipelineProfile(),
    )

    assert result.consolidated_analysis_id
    assert recommendation.calls == []
    assert perception.calls == []
    assert ranking.calls == []


def test_pipeline_rejects_context_hash_mismatch_before_paid_work() -> None:
    pipeline, _, _, _, recommendation, perception, ranking, context = _pipeline()

    with pytest.raises(AnalysisContextReferenceError, match="hash"):
        pipeline.analyze_run(
            run_id=RUN_ID,
            context_reference=AnalysisContextReference(
                context_id=context.id,
                context_sha256="f" * 64,
            ),
            analysis_profile=AnalysisPipelineProfile(),
        )

    assert recommendation.calls == []
    assert perception.calls == []
    assert ranking.calls == []


def test_pipeline_profile_requires_complete_versioned_analyzer_set() -> None:
    with pytest.raises(ValidationError, match="complete v1"):
        AnalysisPipelineProfile(analyzers=["entity_mention"])

    with pytest.raises(ValidationError, match="schema_version"):
        AnalysisPipelineProfile(schema_version="analysis-profile/2.0")


def test_pipeline_rejects_mismatched_reusable_normalization() -> None:
    (
        pipeline,
        _,
        normalizations,
        _,
        recommendation,
        perception,
        ranking,
        context,
    ) = _pipeline()
    assert normalizations.persisted is None
    reference = AnalysisContextReference(
        context_id=context.id,
        context_sha256=context.document_sha256,
    )
    pipeline.analyze_run(
        run_id=RUN_ID,
        context_reference=reference,
        analysis_profile=AnalysisPipelineProfile(),
    )
    assert normalizations.persisted is not None
    corrupted_document = dict(normalizations.persisted.document)
    corrupted_document["provenance"] = {
        **corrupted_document["provenance"],
        "normalizer_version": "stale-version",
    }
    normalizations.persisted = replace(
        normalizations.persisted,
        document=corrupted_document,
    )

    with pytest.raises(ReusableNormalizationInvalid, match="lookup identity"):
        pipeline.analyze_run(
            run_id=RUN_ID,
            context_reference=reference,
            analysis_profile=AnalysisPipelineProfile(),
        )

    assert len(recommendation.calls) == 1
    assert len(perception.calls) == 1
    assert len(ranking.calls) == 1
