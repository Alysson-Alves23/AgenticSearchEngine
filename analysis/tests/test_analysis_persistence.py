from __future__ import annotations

import os
from hashlib import sha256
from uuid import UUID

import orjson
import psycopg
import pytest

from agent_visibility_analysis.normalization.model import (
    NormalizationProvenance,
    NormalizationStatus,
    NormalizedProbe,
    NormalizedSearch,
    NormalizedTarget,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    AnalysisContext,
    CitationAttributionAnalysis,
    CitationSourceObservation,
    CitationSupportAttribution,
    CitationSupportLocalizationStatus,
    ConsolidatedEntityObservation,
    ConsolidatedProbeAnalysis,
    ConsolidatedProbeSources,
    EntityMention,
    EntityPerception,
    EntityRanking,
    EntityRecommendation,
    JudgeExecutionMetadata,
    PerceptionAnalysis,
    ProbeAnalysis,
    RankingAnalysis,
    RankingEvidence,
    RankingRelation,
    RecommendationAnalysis,
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationJudgeResult,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.recommendation import (
    FakeRecommendationJudge,
    RecommendationAnalyzer,
)
from agent_visibility_analysis.probe_analysis.repository import (
    AnalysisDocument,
    ProbeAnalysisRepository,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


def database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def connect_factory():
    dsn = database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    return connect


def recommendation_analysis(
    *,
    run_id: UUID = RUN_ID,
    analyzer_version: str = "1.0.0",
    judge_version: str = "1.0.0",
    provider: str = "gemini",
    requested_model: str = "gemini-test-model",
    prompt_version: str = "recommendation-prompt-1.0.0",
    reported_model: str | None = "gemini-reported-model",
) -> RecommendationAnalysis:
    return RecommendationAnalysis(
        run_id=run_id,
        normalization_id=NORMALIZATION_ID,
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        analyzer="recommendation",
        analyzer_version=analyzer_version,
        judge="recommendation-judge",
        judge_version=judge_version,
        provider=provider,
        requested_model=requested_model,
        reported_model=reported_model,
        prompt_version=prompt_version,
        text_available=True,
        entities=[
            EntityRecommendation(
                entity_id=HUBSPOT_ID,
                decision=RecommendationDecision.RECOMMENDED,
                strength=RecommendationStrength.PRIMARY,
                explicitly_recommended=True,
                explicitly_discouraged=False,
                evidence=[
                    RecommendationEvidence(
                        start=0,
                        end=22,
                        text="Eu escolheria HubSpot.",
                    )
                ],
            )
        ],
    )


def perception_analysis() -> PerceptionAnalysis:
    return PerceptionAnalysis(
        run_id=RUN_ID,
        normalization_id=NORMALIZATION_ID,
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        analyzer="perception",
        analyzer_version="1.0.0",
        judge="perception-judge",
        judge_version="1.0.0",
        provider="gemini",
        requested_model="gemini-test-model",
        reported_model="gemini-reported-model",
        prompt_version="perception-prompt-1.0.0",
        text_available=True,
        entities=[
            EntityPerception(
                entity_id=HUBSPOT_ID,
                perceptions=[],
            )
        ],
    )


def entity_mention_analysis() -> ProbeAnalysis:
    return ProbeAnalysis(
        schema_version="1.0",
        run_id=RUN_ID,
        normalization_id=NORMALIZATION_ID,
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        text_available=True,
        analyzer="entity-mention",
        analyzer_version="1.0.0",
        entities=[
            EntityMention(
                entity_id=HUBSPOT_ID,
                canonical_name="HubSpot",
                mentioned=True,
                mentions=[],
            )
        ],
    )


def ranking_analysis() -> RankingAnalysis:
    evidence = RankingEvidence(
        start=0,
        end=10,
        text="1. HubSpot",
    )
    return RankingAnalysis(
        run_id=RUN_ID,
        normalization_id=NORMALIZATION_ID,
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        analyzer="ranking",
        analyzer_version="1.0.0",
        judge="ranking-judge",
        judge_version="1.0.0",
        provider="gemini",
        requested_model="gemini-test-model",
        reported_model="gemini-reported-model",
        prompt_version="ranking-prompt-1.0.0",
        text_available=True,
        entities=[
            EntityRanking(
                entity_id=HUBSPOT_ID,
                position=1,
                explicitly_ranked=True,
                evidence=[evidence],
            ),
            EntityRanking(
                entity_id=SALESFORCE_ID,
                position=None,
                explicitly_ranked=False,
                evidence=[],
            ),
        ],
        relations=[
            RankingRelation(
                ahead_entity_id=HUBSPOT_ID,
                behind_entity_id=SALESFORCE_ID,
                evidence=[evidence],
            )
        ],
    )


def citation_attribution_analysis() -> CitationAttributionAnalysis:
    return CitationAttributionAnalysis(
        run_id=RUN_ID,
        normalization_id=NORMALIZATION_ID,
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        text_available=True,
        analyzer="citation-attribution",
        analyzer_version="1.0.0",
        citations=[
            CitationSourceObservation(
                source_index=3,
                url="https://example.test/hubspot",
                title="HubSpot source",
            )
        ],
        supports=[
            CitationSupportAttribution(
                support_index=0,
                source_indices=[3],
                localization_status=(
                    CitationSupportLocalizationStatus.PROVIDED_SPAN
                ),
                start=0,
                end=22,
                text="Eu escolheria HubSpot.",
                entity_ids=[HUBSPOT_ID],
            )
        ],
    )


def consolidated_probe_analysis() -> ConsolidatedProbeAnalysis:
    return ConsolidatedProbeAnalysis(
        run_id=RUN_ID,
        normalization_id=NORMALIZATION_ID,
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        text_available=True,
        analyzer="consolidated-probe",
        analyzer_version="1.0.0",
        sources=ConsolidatedProbeSources(
            entity_mention=AnalysisComponentReference(
                analysis_id=UUID("11111111-1111-1111-1111-111111111111"),
                analysis_type="entity_mention",
                document_sha256="1" * 64,
            ),
            recommendation=AnalysisComponentReference(
                analysis_id=UUID("22222222-2222-2222-2222-222222222222"),
                analysis_type="recommendation",
                document_sha256="2" * 64,
            ),
            perception=AnalysisComponentReference(
                analysis_id=UUID("33333333-3333-3333-3333-333333333333"),
                analysis_type="perception",
                document_sha256="3" * 64,
            ),
            ranking=AnalysisComponentReference(
                analysis_id=UUID("44444444-4444-4444-4444-444444444444"),
                analysis_type="ranking",
                document_sha256="4" * 64,
            ),
            citation_attribution=AnalysisComponentReference(
                analysis_id=UUID("55555555-5555-5555-5555-555555555555"),
                analysis_type="citation_attribution",
                document_sha256="5" * 64,
            ),
        ),
        entities=[
            ConsolidatedEntityObservation(
                entity_id=HUBSPOT_ID,
                mention=EntityMention(
                    entity_id=HUBSPOT_ID,
                    canonical_name="HubSpot",
                    mentioned=True,
                    mentions=[],
                ),
                recommendation=EntityRecommendation(
                    entity_id=HUBSPOT_ID,
                    decision=RecommendationDecision.RECOMMENDED,
                    strength=RecommendationStrength.PRIMARY,
                    explicitly_recommended=True,
                    explicitly_discouraged=False,
                    evidence=[],
                ),
                perception=EntityPerception(
                    entity_id=HUBSPOT_ID,
                    perceptions=[],
                ),
                ranking=EntityRanking(
                    entity_id=HUBSPOT_ID,
                    position=None,
                    explicitly_ranked=False,
                    evidence=[],
                ),
                citation_support_indices=[],
            )
        ],
        ranking_relations=[],
        citations=[],
        citation_supports=[],
    )


def test_postgres_persists_generic_analysis_documents_and_is_idempotent() -> None:
    repository = ProbeAnalysisRepository(connect_factory())
    documents: list[tuple[str, AnalysisDocument]] = [
        ("entity_mention", entity_mention_analysis()),
        ("recommendation", recommendation_analysis()),
        ("perception", perception_analysis()),
        ("ranking", ranking_analysis()),
        ("citation_attribution", citation_attribution_analysis()),
        ("consolidated_probe", consolidated_probe_analysis()),
    ]

    for analysis_type, document in documents:
        first_id = repository.save(analysis_type, document)
        second_id = repository.save(analysis_type, document)
        persisted = repository.find(first_id)

        assert first_id == second_id
        assert persisted is not None
        assert persisted.analysis_type == analysis_type
        assert persisted.document == document.model_dump(mode="json")
        expected_hash = sha256(
            orjson.dumps(
                document.model_dump(mode="json"),
                option=orjson.OPT_SORT_KEYS,
            )
        ).hexdigest()
        assert persisted.document_sha256 == expected_hash


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("analyzer_version", "1.1.0"),
        ("judge_version", "1.1.0"),
        ("prompt_version", "recommendation-prompt-1.1.0"),
        ("requested_model", "gemini-next-model"),
    ],
)
def test_new_analysis_versions_coexist_and_old_document_stays_intact(
    field: str,
    value: str,
) -> None:
    repository = ProbeAnalysisRepository(connect_factory())
    original = recommendation_analysis()
    original_id = repository.save("recommendation", original)
    variant = original.model_copy(update={field: value})

    variant_id = repository.save("recommendation", variant)

    assert variant_id != original_id
    persisted_original = repository.find(original_id)
    persisted_variant = repository.find(variant_id)
    assert persisted_original is not None
    assert persisted_variant is not None
    assert persisted_original.document == original.model_dump(mode="json")
    assert persisted_variant.document == variant.model_dump(mode="json")


def test_reported_model_is_not_part_of_identity_and_results_can_coexist() -> None:
    repository = ProbeAnalysisRepository(connect_factory())
    original = recommendation_analysis()
    original_id = repository.save("recommendation", original)
    changed_reported_model = original.model_copy(
        update={"reported_model": "gemini-other-model"}
    )

    changed_id = repository.save("recommendation", changed_reported_model)

    assert changed_id != original_id
    persisted_original = repository.find(original_id)
    persisted_changed = repository.find(changed_id)
    assert persisted_original is not None
    assert persisted_changed is not None
    assert persisted_original.document == original.model_dump(mode="json")
    assert persisted_changed.document == changed_reported_model.model_dump(
        mode="json"
    )


def test_consolidated_selections_with_different_sources_can_coexist() -> None:
    repository = ProbeAnalysisRepository(connect_factory())
    original = consolidated_probe_analysis()
    original_id = repository.save("consolidated_probe", original)
    changed_source = original.sources.recommendation.model_copy(
        update={
            "analysis_id": UUID("99999999-9999-9999-9999-999999999999"),
            "document_sha256": "9" * 64,
        }
    )
    variant = original.model_copy(
        update={
            "sources": original.sources.model_copy(
                update={"recommendation": changed_source}
            )
        }
    )

    variant_id = repository.save("consolidated_probe", variant)

    assert variant_id != original_id
    persisted = repository.find(variant_id)
    assert persisted is not None
    assert persisted.document == variant.model_dump(mode="json")


def test_repository_rejects_mismatched_analysis_type_without_database() -> None:
    def unexpected_connection():
        raise AssertionError("database should not be reached")

    repository = ProbeAnalysisRepository(unexpected_connection)

    with pytest.raises(ValueError, match="does not match"):
        repository.save("perception", recommendation_analysis())


def test_analysis_without_judge_call_is_persistable_with_null_reported_model() -> None:
    repository = ProbeAnalysisRepository(connect_factory())
    normalized = NormalizedProbe(
        schema_version="1.0",
        run_id=RUN_ID,
        status=NormalizationStatus.NO_RESPONSE,
        target=NormalizedTarget(
            provider="gemini",
            surface="generate-content",
            requested_model="gemini-test-model",
        ),
        response=None,
        citations=[],
        citation_supports=[],
        search=NormalizedSearch(observed=False),
        provenance=NormalizationProvenance(
            response_artifact_id=None,
            response_sha256=None,
            normalizer="gemini-generate-content",
            normalizer_version="1.0.0",
        ),
    )
    mentions = EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(language="pt-BR", entities=[]),
        normalization_id=NORMALIZATION_ID,
    )
    judge = FakeRecommendationJudge(
        RecommendationJudgeResult(
            decisions=[],
            execution=JudgeExecutionMetadata(
                provider="fake",
                requested_model="fake-model",
                reported_model="must-not-leak",
                prompt_version="fake-prompt-1.0.0",
            ),
        )
    )
    analysis = RecommendationAnalyzer(judge).analyze(
        "Qual CRM devo escolher?",
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    assert judge.calls == []
    assert analysis.reported_model is None
    analysis_id = repository.save("recommendation", analysis)
    persisted = repository.find(analysis_id)

    assert persisted is not None
    assert persisted.reported_model is None
    assert persisted.document == analysis.model_dump(mode="json")


def test_analysis_persistence_does_not_modify_capture() -> None:
    connect = connect_factory()
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
                SELECT id, record_sha256
                FROM public.probe_runs
                ORDER BY created_at, id
                LIMIT 1
                """
        )
        row = cursor.fetchone()
    if row is None:
        pytest.skip("Capture database has no probe_runs fixture")

    run_id, before_sha256 = row
    repository = ProbeAnalysisRepository(connect)
    original = recommendation_analysis(run_id=run_id)
    original_id = repository.save("recommendation", original)
    conflicting = original.model_copy(
        update={"entities": []},
    )

    conflicting_id = repository.save("recommendation", conflicting)

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT record_sha256 FROM public.probe_runs WHERE id = %s",
            (run_id,),
        )
        row_after = cursor.fetchone()

    assert row_after is not None
    assert row_after[0] == before_sha256
    assert conflicting_id != original_id
