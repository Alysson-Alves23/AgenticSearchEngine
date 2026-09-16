from __future__ import annotations

import os
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from agent_visibility_analysis.normalization.capture_repository import (
    CaptureEvidenceRepository,
)
from agent_visibility_analysis.normalization.repository import (
    NormalizationRepository,
)
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    EntityPerception,
    JudgeExecutionMetadata,
    PerceptionJudgeResult,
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
    AnalysisPipeline,
    AnalysisPipelineProfile,
)
from agent_visibility_analysis.probe_analysis.ranking import FakeRankingJudge
from agent_visibility_analysis.probe_analysis.recommendation import (
    FakeRecommendationJudge,
)
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)

RUN_ID = UUID("10000000-0000-0000-0000-000000000061")
RESPONSE = "HubSpot é popular, mas para este cenário eu escolheria Salesforce."


def _database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_postgres_pipeline_persists_exact_chain_and_reuses_judges() -> None:
    dsn = _database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    hubspot_id = uuid4()
    salesforce_id = uuid4()
    context_repository = AnalysisContextRepository(connect)
    persisted_context = context_repository.save(
        AnalysisContext(
            language="pt-BR",
            entities=[
                EntityDefinition(
                    entity_id=hubspot_id,
                    canonical_name="HubSpot",
                    domains=["hubspot.com"],
                ),
                EntityDefinition(
                    entity_id=salesforce_id,
                    canonical_name="Salesforce",
                    domains=["salesforce.com"],
                ),
            ],
        )
    )

    def execution(prompt_version: str) -> JudgeExecutionMetadata:
        return JudgeExecutionMetadata(
            provider="fake",
            requested_model="fake-model",
            reported_model="fake-reported-model",
            prompt_version=prompt_version,
        )

    def recommendation(
        query: str,
        response_text: str,
        language: str,
        entities: list[Any],
    ) -> RecommendationJudgeResult:
        assert query == "Qual CRM devo escolher?"
        assert response_text == RESPONSE
        assert language == "pt-BR"
        assert {entity.entity_id for entity in entities} == {
            hubspot_id,
            salesforce_id,
        }
        return RecommendationJudgeResult(
            decisions=[
                RecommendationJudgeDecision(
                    entity_id=hubspot_id,
                    decision=RecommendationDecision.NEUTRAL,
                    strength=RecommendationStrength.NONE,
                    evidence=[
                        RecommendationEvidence(
                            start=0,
                            end=len(RESPONSE),
                            text=RESPONSE,
                        )
                    ],
                ),
                RecommendationJudgeDecision(
                    entity_id=salesforce_id,
                    decision=RecommendationDecision.RECOMMENDED,
                    strength=RecommendationStrength.PRIMARY,
                    evidence=[
                        RecommendationEvidence(
                            start=0,
                            end=len(RESPONSE),
                            text=RESPONSE,
                        )
                    ],
                ),
            ],
            execution=execution("fake-prompt-1.0.0"),
        )

    def perception(*_: Any) -> PerceptionJudgeResult:
        return PerceptionJudgeResult(
            entities=[
                EntityPerception(entity_id=hubspot_id),
                EntityPerception(entity_id=salesforce_id),
            ],
            execution=execution("fake-perception-prompt-1.0.0"),
        )

    def ranking(*_: Any) -> RankingJudgeResult:
        return RankingJudgeResult(
            decisions=[
                RankingJudgeDecision(entity_id=hubspot_id),
                RankingJudgeDecision(entity_id=salesforce_id),
            ],
            execution=execution("fake-ranking-prompt-1.0.0"),
        )

    recommendation_judge = FakeRecommendationJudge(recommendation)
    perception_judge = FakePerceptionJudge(perception)
    ranking_judge = FakeRankingJudge(ranking)
    analysis_repository = ProbeAnalysisRepository(connect)
    pipeline = AnalysisPipeline(
        capture=CaptureEvidenceRepository(connect),
        normalizations=NormalizationRepository(connect),
        contexts=context_repository,
        analyses=analysis_repository,
        recommendation_judge=recommendation_judge,
        perception_judge=perception_judge,
        ranking_judge=ranking_judge,
    )
    reference = AnalysisContextReference(
        context_id=persisted_context.id,
        context_sha256=persisted_context.document_sha256,
    )

    first = pipeline.analyze_run(
        run_id=RUN_ID,
        context_reference=reference,
        analysis_profile=AnalysisPipelineProfile(),
    )
    second = pipeline.analyze_run(
        run_id=RUN_ID,
        context_reference=reference,
        analysis_profile=AnalysisPipelineProfile(),
    )

    assert len(recommendation_judge.calls) == 1
    assert len(perception_judge.calls) == 1
    assert len(ranking_judge.calls) == 1
    assert all(second.reused.model_dump().values())
    assert second.consolidated_analysis_id == first.consolidated_analysis_id
    consolidated = analysis_repository.find(first.consolidated_analysis_id)
    assert consolidated is not None
    assert consolidated.context_id == persisted_context.id
    assert consolidated.context_sha256 == persisted_context.document_sha256
    assert consolidated.document["sources"]["recommendation"][
        "analysis_id"
    ] == str(first.recommendation_analysis_id)
