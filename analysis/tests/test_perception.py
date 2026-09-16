from __future__ import annotations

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
    EntityPerception,
    JudgeExecutionMetadata,
    NormalizationStatus,
    PerceptionAnalysis,
    PerceptionEvidence,
    PerceptionJudgeResult,
    PerceptionPolarity,
)
from agent_visibility_analysis.probe_analysis.perception import (
    FakePerceptionJudge,
    InvalidPerceptionJudgeResult,
    PerceptionAnalyzer,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
UNKNOWN_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


def fake_perception_result(
    *,
    entities: list[EntityPerception],
    execution: JudgeExecutionMetadata | None = None,
) -> PerceptionJudgeResult:
    return PerceptionJudgeResult(
        entities=entities,
        execution=execution
        or JudgeExecutionMetadata(
            provider="fake",
            requested_model="fake-model",
            prompt_version="fake-perception-prompt-1.0.0",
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
    normalized = ProbeNormalizationService().normalize(
        ProbeEvidence(
            run_id=RUN_ID,
            provider="gemini",
            surface="generate-content",
            requested_model="gemini-test-model",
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
                ),
                EntityDefinition(
                    entity_id=SALESFORCE_ID,
                    canonical_name="Salesforce",
                ),
            ],
        ),
    )
    return normalized, mentions


def perception(
    response_text: str,
    entity_id: UUID,
    excerpt: str,
    polarity: PerceptionPolarity,
) -> EntityPerception:
    start = response_text.index(excerpt)
    return EntityPerception(
        entity_id=entity_id,
        perceptions=[
            PerceptionEvidence(
                start=start,
                end=start + len(excerpt),
                text=excerpt,
                polarity=polarity,
            )
        ],
    )


def test_positive_perception_preserves_literal_evidence() -> None:
    response_text = "HubSpot é fácil de usar."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                perception(
                    response_text,
                    HUBSPOT_ID,
                    "fácil de usar",
                    PerceptionPolarity.POSITIVE,
                )
            ]
        )
    )

    result = PerceptionAnalyzer(judge).analyze(
        "Qual CRM devo escolher?",
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    assert result.entities[0].perceptions[0].text == "fácil de usar"
    assert result.entities[0].perceptions[0].polarity is PerceptionPolarity.POSITIVE
    assert result.entities[1].perceptions == []
    assert result.text_available is True
    assert result.normalization_id == NORMALIZATION_ID
    assert result.schema_version == "1.0"
    assert result.normalization_status is NormalizationStatus.NORMALIZED
    assert result.judge == "fake-perception-judge"
    assert result.provider == "fake"
    assert result.requested_model == "fake-model"
    assert result.prompt_version == "fake-perception-prompt-1.0.0"


def test_analysis_uses_all_metadata_from_the_judge_execution() -> None:
    response_text = "HubSpot é fácil de usar."
    normalized, mentions = normalized_and_mentions(response_text)
    execution = JudgeExecutionMetadata(
        provider="gemini-router",
        requested_model="gemini-dynamic-model",
        reported_model="gemini-revision-2",
        prompt_version="perception-prompt-2.0.0",
    )
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                perception(
                    response_text,
                    HUBSPOT_ID,
                    "fácil de usar",
                    PerceptionPolarity.POSITIVE,
                )
            ],
            execution=execution,
        )
    )

    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    assert result.provider == execution.provider
    assert result.requested_model == execution.requested_model
    assert result.reported_model == execution.reported_model
    assert result.prompt_version == execution.prompt_version


def test_negative_perception_preserves_literal_evidence() -> None:
    response_text = "HubSpot é caro para pequenas empresas."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                perception(
                    response_text,
                    HUBSPOT_ID,
                    "caro para pequenas empresas",
                    PerceptionPolarity.NEGATIVE,
                )
            ]
        )
    )

    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    evidence = result.entities[0].perceptions[0]
    assert evidence.polarity is PerceptionPolarity.NEGATIVE
    assert response_text[evidence.start : evidence.end] == evidence.text


def test_one_entity_can_have_multiple_perceptions() -> None:
    response_text = "HubSpot é fácil de usar, mas caro."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                EntityPerception(
                    entity_id=HUBSPOT_ID,
                    perceptions=[
                        PerceptionEvidence(
                            start=response_text.index("fácil de usar"),
                            end=response_text.index("fácil de usar")
                            + len("fácil de usar"),
                            text="fácil de usar",
                            polarity=PerceptionPolarity.POSITIVE,
                        ),
                        PerceptionEvidence(
                            start=response_text.index("caro"),
                            end=response_text.index("caro") + len("caro"),
                            text="caro",
                            polarity=PerceptionPolarity.NEGATIVE,
                        ),
                    ],
                )
            ]
        )
    )

    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    assert [
        (item.text, item.polarity)
        for item in result.entities[0].perceptions
    ] == [
        ("fácil de usar", PerceptionPolarity.POSITIVE),
        ("caro", PerceptionPolarity.NEGATIVE),
    ]


def test_neutral_mention_can_have_no_perceptions() -> None:
    response_text = "HubSpot aparece entre as opções avaliadas."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[EntityPerception(entity_id=HUBSPOT_ID)]
        )
    )

    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    assert result.entities[0].perceptions == []
    assert len(judge.calls) == 1


def test_recommendation_is_not_turned_into_perception() -> None:
    response_text = (
        "Salesforce é robusto, mas para este caso eu escolheria HubSpot."
    )
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                perception(
                    response_text,
                    SALESFORCE_ID,
                    "robusto",
                    PerceptionPolarity.POSITIVE,
                ),
                EntityPerception(entity_id=HUBSPOT_ID),
            ]
        )
    )

    result = PerceptionAnalyzer(judge).analyze(
        "Qual CRM devo escolher?", normalized, mentions
    )

    assert [item.text for item in result.entities[0].perceptions] == []
    assert [item.text for item in result.entities[1].perceptions] == ["robusto"]


def test_only_mentioned_entities_are_sent_to_judge() -> None:
    response_text = "HubSpot é fácil de usar."
    normalized, mentions = normalized_and_mentions(response_text)

    def result_for_received_entities(
        _query: str,
        _response_text: str,
        _language: str,
        entities: list,
    ) -> PerceptionJudgeResult:
        return fake_perception_result(
            entities=[
                EntityPerception(entity_id=entity.entity_id)
                for entity in entities
            ]
        )

    judge = FakePerceptionJudge(result_for_received_entities)
    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    assert len(judge.calls) == 1
    received_entities = judge.calls[0][3]
    assert [entity.entity_id for entity in received_entities] == [HUBSPOT_ID]
    assert result.entities[1].perceptions == []


def test_no_mentioned_entity_does_not_call_judge() -> None:
    normalized, mentions = normalized_and_mentions("Outra ferramenta é popular.")
    judge = FakePerceptionJudge(fake_perception_result(entities=[]))

    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    assert judge.calls == []
    assert result.text_available is True
    assert result.reported_model is None
    assert all(entity.perceptions == [] for entity in result.entities)


def test_missing_response_does_not_call_judge() -> None:
    normalized, mentions = normalized_and_mentions(None)
    judge = FakePerceptionJudge(fake_perception_result(entities=[]))

    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.", normalized, mentions
    )

    assert judge.calls == []
    assert result.text_available is False
    assert result.reported_model is None
    assert all(entity.perceptions == [] for entity in result.entities)


@pytest.mark.parametrize(
    "bad_result",
    [
        fake_perception_result(
            entities=[EntityPerception(entity_id=UNKNOWN_ID)]
        ),
        fake_perception_result(entities=[]),
        fake_perception_result(
            entities=[
                EntityPerception(entity_id=HUBSPOT_ID),
                EntityPerception(entity_id=HUBSPOT_ID),
            ]
        ),
    ],
)
def test_unknown_missing_or_duplicate_entity_is_rejected(bad_result) -> None:
    response_text = "HubSpot é fácil de usar."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(bad_result)

    with pytest.raises(InvalidPerceptionJudgeResult):
        PerceptionAnalyzer(judge).analyze(
            "Descreva os CRMs.", normalized, mentions
        )


def test_invalid_evidence_span_is_rejected_instead_of_corrected() -> None:
    response_text = "HubSpot é fácil de usar."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                EntityPerception(
                    entity_id=HUBSPOT_ID,
                    perceptions=[
                        PerceptionEvidence(
                            start=0,
                            end=7,
                            text="Salesforce",
                            polarity=PerceptionPolarity.POSITIVE,
                        )
                    ],
                )
            ]
        )
    )

    with pytest.raises(InvalidPerceptionJudgeResult, match="does not match"):
        PerceptionAnalyzer(judge).analyze(
            "Descreva os CRMs.", normalized, mentions
        )


def test_same_input_and_same_fake_produce_identical_output() -> None:
    response_text = "HubSpot é fácil de usar."
    normalized, mentions = normalized_and_mentions(response_text)
    judge = FakePerceptionJudge(
        fake_perception_result(
            entities=[
                perception(
                    response_text,
                    HUBSPOT_ID,
                    "fácil de usar",
                    PerceptionPolarity.POSITIVE,
                )
            ]
        )
    )
    analyzer = PerceptionAnalyzer(judge)

    first = analyzer.analyze("Descreva os CRMs.", normalized, mentions)
    second = analyzer.analyze("Descreva os CRMs.", normalized, mentions)

    assert isinstance(first, PerceptionAnalysis)
    assert first == second
