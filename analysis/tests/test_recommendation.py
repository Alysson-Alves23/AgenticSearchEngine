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
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationJudgeDecision,
    RecommendationJudgeResult,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.recommendation import (
    FakeRecommendationJudge,
    InvalidRecommendationJudgeResult,
    RecommendationAnalyzer,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
UNKNOWN_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


def fake_judge_result(
    *,
    decisions: list[RecommendationJudgeDecision],
    execution: JudgeExecutionMetadata | None = None,
) -> RecommendationJudgeResult:
    return RecommendationJudgeResult(
        decisions=decisions,
        execution=execution
        or JudgeExecutionMetadata(
            provider="fake",
            requested_model="fake-model",
            prompt_version="fake-prompt-1.0.0",
        ),
    )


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
    evidence = ProbeEvidence(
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
    normalized = ProbeNormalizationService().normalize(evidence)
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
    )
    return normalized, mentions


def evidence(text: str, excerpt: str) -> RecommendationEvidence:
    start = text.index(excerpt)
    return RecommendationEvidence(
        start=start,
        end=start + len(excerpt),
        text=excerpt,
    )


def decision(
    entity_id: UUID,
    decision_value: RecommendationDecision,
    strength: RecommendationStrength,
    response_text: str,
) -> RecommendationJudgeDecision:
    return RecommendationJudgeDecision(
        entity_id=entity_id,
        decision=decision_value,
        strength=strength,
        evidence=[
            RecommendationEvidence(
                start=0,
                end=len(response_text),
                text=response_text,
            )
        ],
    )


def test_judge_receives_original_query_and_drives_primary_recommendation() -> None:
    response_text = "Eu ficaria com HubSpot."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    HUBSPOT_ID,
                    RecommendationDecision.RECOMMENDED,
                    RecommendationStrength.PRIMARY,
                    response_text,
                ),
            ]
        )
    )

    result = RecommendationAnalyzer(judge).analyze(
        "Qual CRM devo escolher?",
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    assert len(judge.calls) == 1
    query, received_text, received_language, received_entities = judge.calls[0]
    assert query == "Qual CRM devo escolher?"
    assert received_text == response_text
    assert received_language == "pt-BR"
    assert [entity.entity_id for entity in received_entities] == [HUBSPOT_ID]
    assert received_entities[0].mentions[0].text == "HubSpot"

    hubspot, salesforce = result.entities
    assert hubspot.decision is RecommendationDecision.RECOMMENDED
    assert hubspot.strength is RecommendationStrength.PRIMARY
    assert hubspot.explicitly_recommended is True
    assert hubspot.explicitly_discouraged is False
    assert salesforce.decision is RecommendationDecision.NEUTRAL
    assert salesforce.evidence == []
    assert result.run_id == RUN_ID
    assert result.normalization_id == NORMALIZATION_ID
    assert result.schema_version == "1.0"
    assert result.normalization_status is NormalizationStatus.NORMALIZED
    assert result.language == "pt-BR"
    assert result.analyzer == "recommendation"
    assert result.analyzer_version == "1.0.0"
    assert result.judge == "fake-recommendation-judge"
    assert result.judge_version == "1.0.0"
    assert result.provider == "fake"
    assert result.requested_model == "fake-model"
    assert result.reported_model is None
    assert result.prompt_version == "fake-prompt-1.0.0"
    assert result.text_available is True


def test_analysis_uses_all_metadata_from_the_judge_execution() -> None:
    response_text = "Eu ficaria com HubSpot."
    normalized, mentions = normalized_and_mentions(response_text)
    execution = JudgeExecutionMetadata(
        provider="gemini-router",
        requested_model="gemini-dynamic-model",
        reported_model="gemini-revision-2",
        prompt_version="recommendation-prompt-2.0.0",
    )
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    HUBSPOT_ID,
                    RecommendationDecision.RECOMMENDED,
                    RecommendationStrength.PRIMARY,
                    response_text,
                )
            ],
            execution=execution,
        )
    )

    result = RecommendationAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert result.provider == execution.provider
    assert result.requested_model == execution.requested_model
    assert result.reported_model == execution.reported_model
    assert result.prompt_version == execution.prompt_version


@pytest.mark.parametrize("response_text", [
    "HubSpot é popular.",
    "HubSpot possui CRM gratuito.",
])
def test_neutral_decisions_come_from_judge_not_regex(
    response_text: str,
) -> None:
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    HUBSPOT_ID,
                    RecommendationDecision.NEUTRAL,
                    RecommendationStrength.NONE,
                    response_text,
                ),
            ]
        )
    )

    result = RecommendationAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert result.entities[0].explicitly_recommended is False
    assert result.entities[0].explicitly_discouraged is False
    assert result.entities[0].evidence[0].text == response_text


def test_negative_and_positive_decisions_remain_separate_per_entity() -> None:
    response_text = "Não recomendo HubSpot; escolheria Salesforce."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                RecommendationJudgeDecision(
                    entity_id=HUBSPOT_ID,
                    decision=RecommendationDecision.DISCOURAGED,
                    strength=RecommendationStrength.NONE,
                    evidence=[evidence(response_text, "Não recomendo HubSpot")],
                ),
                RecommendationJudgeDecision(
                    entity_id=SALESFORCE_ID,
                    decision=RecommendationDecision.RECOMMENDED,
                    strength=RecommendationStrength.PRIMARY,
                    evidence=[evidence(response_text, "escolheria Salesforce")],
                ),
            ]
        )
    )

    result = RecommendationAnalyzer(judge).analyze(
        "Quais CRMs devo evitar?", normalized, mentions
    )

    hubspot, salesforce = result.entities
    assert hubspot.decision is RecommendationDecision.DISCOURAGED
    assert hubspot.explicitly_discouraged is True
    assert hubspot.explicitly_recommended is False
    assert salesforce.decision is RecommendationDecision.RECOMMENDED
    assert salesforce.strength is RecommendationStrength.PRIMARY


def test_two_entities_can_be_recommended_as_alternatives() -> None:
    response_text = "HubSpot e Salesforce são boas alternativas."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    HUBSPOT_ID,
                    RecommendationDecision.RECOMMENDED,
                    RecommendationStrength.ALTERNATIVE,
                    response_text,
                ),
                decision(
                    SALESFORCE_ID,
                    RecommendationDecision.RECOMMENDED,
                    RecommendationStrength.ALTERNATIVE,
                    response_text,
                ),
            ]
        )
    )

    result = RecommendationAnalyzer(judge).analyze(
        "Quais opções devo considerar?", normalized, mentions
    )

    assert [entity.decision for entity in result.entities] == [
        RecommendationDecision.RECOMMENDED,
        RecommendationDecision.RECOMMENDED,
    ]
    assert [entity.strength for entity in result.entities] == [
        RecommendationStrength.ALTERNATIVE,
        RecommendationStrength.ALTERNATIVE,
    ]


def test_missing_response_does_not_call_judge() -> None:
    normalized, mentions = normalized_and_mentions(None)
    judge = FakeRecommendationJudge(fake_judge_result(decisions=[]))

    result = RecommendationAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert judge.calls == []
    assert result.text_available is False
    assert result.reported_model is None
    assert all(
        entity.decision is RecommendationDecision.NEUTRAL
        for entity in result.entities
    )


def test_no_mentioned_entity_does_not_call_judge() -> None:
    response_text = "Outra ferramenta é popular."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(fake_judge_result(decisions=[]))

    result = RecommendationAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert judge.calls == []
    assert result.text_available is True
    assert result.reported_model is None
    assert all(entity.decision is RecommendationDecision.NEUTRAL for entity in result.entities)
    assert all(entity.evidence == [] for entity in result.entities)


def test_unknown_entity_returned_by_judge_is_rejected() -> None:
    response_text = "HubSpot é popular."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    UNKNOWN_ID,
                    RecommendationDecision.NEUTRAL,
                    RecommendationStrength.NONE,
                    response_text,
                ),
                decision(
                    SALESFORCE_ID,
                    RecommendationDecision.NEUTRAL,
                    RecommendationStrength.NONE,
                    response_text,
                ),
            ]
        )
    )

    with pytest.raises(InvalidRecommendationJudgeResult):
        RecommendationAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def test_invalid_evidence_span_is_rejected_instead_of_corrected() -> None:
    response_text = "HubSpot é popular."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                RecommendationJudgeDecision(
                    entity_id=HUBSPOT_ID,
                    decision=RecommendationDecision.NEUTRAL,
                    strength=RecommendationStrength.NONE,
                    evidence=[
                        RecommendationEvidence(
                            start=0,
                            end=7,
                            text="Salesforce",
                        )
                    ],
                ),
            ]
        )
    )

    with pytest.raises(InvalidRecommendationJudgeResult, match="does not match"):
        RecommendationAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def test_incompatible_decision_and_strength_are_rejected() -> None:
    response_text = "HubSpot é popular."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    HUBSPOT_ID,
                    RecommendationDecision.RECOMMENDED,
                    RecommendationStrength.NONE,
                    response_text,
                ),
            ]
        )
    )

    with pytest.raises(InvalidRecommendationJudgeResult, match="strength"):
        RecommendationAnalyzer(judge).analyze(
            "Qual CRM devo escolher?", normalized, mentions
        )


def test_same_input_and_same_fake_produce_identical_output() -> None:
    response_text = "HubSpot é popular."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakeRecommendationJudge(
        fake_judge_result(
            decisions=[
                decision(
                    HUBSPOT_ID,
                    RecommendationDecision.NEUTRAL,
                    RecommendationStrength.NONE,
                    response_text,
                ),
            ]
        )
    )
    analyzer = RecommendationAnalyzer(judge)

    first = analyzer.analyze("Qual CRM devo escolher?", normalized, mentions)
    second = analyzer.analyze("Qual CRM devo escolher?", normalized, mentions)

    assert first == second
