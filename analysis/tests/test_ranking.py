import json
from uuid import UUID

import pytest

from agent_visibility_analysis.normalization.model import ProbeEvidence
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    JudgeExecutionMetadata,
    NormalizationStatus,
    RankingEvidence,
    RankingJudgeDecision,
    RankingJudgeResult,
    RankingRelation,
)
from agent_visibility_analysis.probe_analysis.ranking import (
    FakeRankingJudge,
    InvalidRankingJudgeResult,
    RankingAnalyzer,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
UNKNOWN_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


def normalized_and_mentions(text: str | None):
    body = (
        json.dumps(
            {
                "modelVersion": "gemini-reported-model",
                "candidates": [
                    {"content": {"parts": [{"text": text or ""}]}}
                ],
            }
        ).encode()
        if text is not None
        else None
    )
    normalized = ProbeNormalizationService().normalize(
        ProbeEvidence(
            run_id=RUN_ID,
            provider="gemini",
            surface="generate-content",
            requested_model="gemini-3-flash-preview",
            reported_model=None,
            response_artifact_id=None,
            response_sha256=None,
            response_body=body,
            outcome="RESPONSE" if body is not None else "TIMEOUT",
        )
    )
    mentions = EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(
            language="pt-BR",
            entities=[
                EntityDefinition(
                    entity_id=HUBSPOT_ID,
                    canonical_name="HubSpot",
                    aliases=["HubSpot CRM"],
                ),
                EntityDefinition(
                    entity_id=SALESFORCE_ID,
                    canonical_name="Salesforce",
                    aliases=["SFDC"],
                ),
            ],
        ),
        normalization_id=NORMALIZATION_ID,
    )
    return normalized, mentions


def execution() -> JudgeExecutionMetadata:
    return JudgeExecutionMetadata(
        provider="fake",
        requested_model="fake-model",
        prompt_version="fake-ranking-prompt-1.0.0",
    )


def evidence(text: str, excerpt: str) -> RankingEvidence:
    start = text.index(excerpt)
    return RankingEvidence(start=start, end=start + len(excerpt), text=excerpt)


def decision(
    entity_id: UUID,
    position: int | None,
    response_text: str,
) -> RankingJudgeDecision:
    return RankingJudgeDecision(
        entity_id=entity_id,
        position=position,
        evidence=(
            [evidence(response_text, response_text)] if position is not None else []
        ),
    )


def test_explicit_numbered_positions_are_auditable_and_query_is_forwarded() -> None:
    response_text = "1. Salesforce\n2. HubSpot"
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                decision(SALESFORCE_ID, 1, response_text),
                decision(HUBSPOT_ID, 2, response_text),
            ],
            execution=execution(),
        )
    )

    result = RankingAnalyzer(judge).analyze(
        "Qual CRM devo escolher?",
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    assert len(judge.calls) == 1
    query, received_text, language, entities = judge.calls[0]
    assert query == "Qual CRM devo escolher?"
    assert received_text == response_text
    assert language == "pt-BR"
    assert [entity.entity_id for entity in entities] == [
        HUBSPOT_ID,
        SALESFORCE_ID,
    ]
    assert result.entities[0].position == 2
    assert result.entities[1].position == 1
    assert result.entities[1].evidence[0].text == response_text
    assert result.entities[1].evidence[0].start == 0
    assert result.entities[1].evidence[0].end == len(response_text)
    assert result.entities[1].explicitly_ranked is True
    assert result.normalization_id == NORMALIZATION_ID
    assert result.normalization_status is NormalizationStatus.NORMALIZED
    assert result.analyzer == "ranking"
    assert result.judge == "fake-ranking-judge"


def test_primary_choice_is_explicit_top_one_ranking() -> None:
    response_text = "Minha principal escolha é HubSpot."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[decision(HUBSPOT_ID, 1, response_text)],
            execution=execution(),
        )
    )

    result = RankingAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert result.entities[0].position == 1
    assert result.entities[0].explicitly_ranked is True
    assert result.entities[0].evidence[0].text == response_text
    assert result.entities[1].position is None


def test_unmentioned_entities_are_resolved_locally_and_not_sent_to_judge() -> None:
    response_text = "1. HubSpot"
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[decision(HUBSPOT_ID, 1, response_text)],
            execution=execution(),
        )
    )

    result = RankingAnalyzer(judge).analyze(
        "Liste os melhores CRMs", normalized, mentions
    )

    assert [entity.entity_id for entity in judge.calls[0][3]] == [HUBSPOT_ID]
    assert result.entities[0].position == 1
    assert result.entities[1].position is None
    assert result.entities[1].evidence == []


def test_missing_response_does_not_call_judge() -> None:
    normalized, mentions = normalized_and_mentions(None)
    judge = FakeRankingJudge(
        RankingJudgeResult(decisions=[], execution=execution())
    )

    result = RankingAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert judge.calls == []
    assert result.text_available is False
    assert result.entities[0].position is None
    assert result.entities[0].evidence == []


def test_no_mentioned_entities_does_not_call_judge() -> None:
    normalized, mentions = normalized_and_mentions("Uma descrição sem marcas.")
    judge = FakeRankingJudge(
        RankingJudgeResult(decisions=[], execution=execution())
    )

    result = RankingAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert judge.calls == []
    assert result.text_available is True
    assert all(entity.position is None for entity in result.entities)


@pytest.mark.parametrize(
    "decisions",
    [
        [decision(UNKNOWN_ID, 1, "1. HubSpot")],
        [decision(HUBSPOT_ID, 1, "1. HubSpot"), decision(HUBSPOT_ID, 2, "1. HubSpot")],
        [decision(HUBSPOT_ID, 1, "1. HubSpot"), decision(SALESFORCE_ID, 1, "1. HubSpot")],
    ],
)
def test_invalid_judge_contract_is_rejected(decisions: list[RankingJudgeDecision]) -> None:
    response_text = "1. HubSpot"
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(decisions=decisions, execution=execution())
    )

    with pytest.raises(InvalidRankingJudgeResult):
        RankingAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def test_ranked_entity_requires_literal_evidence() -> None:
    response_text = "1. HubSpot"
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                RankingJudgeDecision(
                    entity_id=HUBSPOT_ID,
                    position=1,
                    evidence=[
                        RankingEvidence(start=0, end=3, text="Salesforce")
                    ],
                ),
                decision(SALESFORCE_ID, None, response_text),
            ],
            execution=execution(),
        )
    )

    with pytest.raises(InvalidRankingJudgeResult):
        RankingAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def ranking_relation(
    ahead_entity_id: UUID,
    behind_entity_id: UUID,
    response_text: str,
    excerpt: str,
) -> RankingRelation:
    return RankingRelation(
        ahead_entity_id=ahead_entity_id,
        behind_entity_id=behind_entity_id,
        evidence=[evidence(response_text, excerpt)],
    )


def test_relation_must_agree_with_absolute_positions() -> None:
    response_text = (
        "1. Salesforce\n2. HubSpot. HubSpot fica à frente de Salesforce."
    )
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                decision(SALESFORCE_ID, 1, response_text),
                decision(HUBSPOT_ID, 2, response_text),
            ],
            relations=[
                ranking_relation(
                    HUBSPOT_ID,
                    SALESFORCE_ID,
                    response_text,
                    "HubSpot fica à frente de Salesforce.",
                )
            ],
            execution=execution(),
        )
    )

    with pytest.raises(
        InvalidRankingJudgeResult,
        match="contradicts absolute positions",
    ):
        RankingAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def test_unranked_entity_cannot_precede_absolute_top_one() -> None:
    response_text = "1. HubSpot. Salesforce fica à frente de HubSpot."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                decision(HUBSPOT_ID, 1, response_text),
                decision(SALESFORCE_ID, None, response_text),
            ],
            relations=[
                ranking_relation(
                    SALESFORCE_ID,
                    HUBSPOT_ID,
                    response_text,
                    "Salesforce fica à frente de HubSpot.",
                )
            ],
            execution=execution(),
        )
    )

    with pytest.raises(
        InvalidRankingJudgeResult,
        match="position 1",
    ):
        RankingAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def test_ranking_relation_graph_must_be_acyclic() -> None:
    response_text = (
        "HubSpot fica à frente de Salesforce; Salesforce fica à frente de "
        "Pipedrive; Pipedrive fica à frente de HubSpot."
    )
    normalized, _ = normalized_and_mentions(response_text)
    mentions = EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(
            language="pt-BR",
            entities=[
                EntityDefinition(entity_id=HUBSPOT_ID, canonical_name="HubSpot"),
                EntityDefinition(
                    entity_id=SALESFORCE_ID,
                    canonical_name="Salesforce",
                ),
                EntityDefinition(
                    entity_id=UNKNOWN_ID,
                    canonical_name="Pipedrive",
                ),
            ],
        ),
        normalization_id=NORMALIZATION_ID,
    )
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                decision(HUBSPOT_ID, None, response_text),
                decision(SALESFORCE_ID, None, response_text),
                decision(UNKNOWN_ID, None, response_text),
            ],
            relations=[
                ranking_relation(
                    HUBSPOT_ID,
                    SALESFORCE_ID,
                    response_text,
                    "HubSpot fica à frente de Salesforce",
                ),
                ranking_relation(
                    SALESFORCE_ID,
                    UNKNOWN_ID,
                    response_text,
                    "Salesforce fica à frente de Pipedrive",
                ),
                ranking_relation(
                    UNKNOWN_ID,
                    HUBSPOT_ID,
                    response_text,
                    "Pipedrive fica à frente de HubSpot",
                ),
            ],
            execution=execution(),
        )
    )

    with pytest.raises(
        InvalidRankingJudgeResult,
        match="acyclic",
    ):
        RankingAnalyzer(judge).analyze(
            "Compare os CRMs.", normalized, mentions
        )


def test_combined_absolute_and_relative_constraints_cannot_cycle() -> None:
    response_text = (
        "1. HubSpot\n3. Pipedrive. Pipedrive fica à frente de Salesforce. "
        "Salesforce fica à frente de HubSpot."
    )
    normalized, _ = normalized_and_mentions(response_text)
    mentions = EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(
            language="pt-BR",
            entities=[
                EntityDefinition(entity_id=HUBSPOT_ID, canonical_name="HubSpot"),
                EntityDefinition(
                    entity_id=SALESFORCE_ID,
                    canonical_name="Salesforce",
                ),
                EntityDefinition(
                    entity_id=UNKNOWN_ID,
                    canonical_name="Pipedrive",
                ),
            ],
        ),
        normalization_id=NORMALIZATION_ID,
    )
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                decision(HUBSPOT_ID, 1, response_text),
                decision(UNKNOWN_ID, 3, response_text),
                decision(SALESFORCE_ID, None, response_text),
            ],
            relations=[
                ranking_relation(
                    UNKNOWN_ID,
                    SALESFORCE_ID,
                    response_text,
                    "Pipedrive fica à frente de Salesforce.",
                ),
                ranking_relation(
                    SALESFORCE_ID,
                    HUBSPOT_ID,
                    response_text,
                    "Salesforce fica à frente de HubSpot.",
                ),
            ],
            execution=execution(),
        )
    )

    with pytest.raises(
        InvalidRankingJudgeResult,
        match="acyclic",
    ):
        RankingAnalyzer(judge).analyze(
            "Compare os CRMs.", normalized, mentions
        )


def test_same_input_and_fake_judge_are_deterministic() -> None:
    response_text = "1. Salesforce\n2. HubSpot"
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[
                decision(SALESFORCE_ID, 1, response_text),
                decision(HUBSPOT_ID, 2, response_text),
            ],
            execution=execution(),
        )
    )
    analyzer = RankingAnalyzer(judge)

    first = analyzer.analyze("Qual CRM?", normalized, mentions)
    second = analyzer.analyze("Qual CRM?", normalized, mentions)

    assert first == second


@pytest.mark.parametrize("language", ["pt-BR", "en-US", "es-ES", "fr-FR"])
def test_language_is_forwarded_without_provider_specific_rules(
    language: str,
) -> None:
    response_text = "1. HubSpot"
    normalized, mentions = normalized_and_mentions(response_text)
    mentions = mentions.model_copy(update={"language": language})
    judge = FakeRankingJudge(
        RankingJudgeResult(
            decisions=[decision(HUBSPOT_ID, 1, response_text)],
            execution=execution(),
        )
    )

    result = RankingAnalyzer(judge).analyze(
        "Which CRM should I choose?", normalized, mentions
    )

    assert judge.calls[0][2] == language
    assert result.language == language
