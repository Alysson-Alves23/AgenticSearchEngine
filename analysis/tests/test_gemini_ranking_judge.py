from __future__ import annotations

import json
import os
from collections.abc import Mapping
from uuid import UUID

import pytest

from agent_visibility_analysis.normalization.model import ProbeEvidence
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.gemini_ranking import (
    GeminiRankingJudge,
    GeminiRankingJudgeEvidenceError,
    GeminiRankingJudgeProviderError,
    GeminiRankingJudgeStructuredOutputError,
    GeminiRankingJudgeTimeoutError,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    JudgeEntity,
    MentionSpan,
)
from agent_visibility_analysis.probe_analysis.ranking import RankingAnalyzer

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
UNKNOWN_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


class FakeTransport:
    def __init__(
        self,
        response_body: bytes,
        error: Exception | None = None,
    ) -> None:
        self.response_body = response_body
        self.error = error
        self.endpoint: str | None = None
        self.headers: dict[str, str] | None = None
        self.body: bytes | None = None
        self.timeout_seconds: float | None = None

    def post(
        self,
        *,
        endpoint: str,
        headers: Mapping[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        self.endpoint = endpoint
        self.headers = dict(headers)
        self.body = body
        self.timeout_seconds = timeout_seconds
        if self.error is not None:
            raise self.error
        return self.response_body


def provider_response(
    decisions: list[dict[str, object]],
    relations: list[dict[str, object]] | None = None,
    *,
    reported_model: str = "gemini-reported-model",
) -> bytes:
    generated = json.dumps(
        {
            "decisions": decisions,
            "relations": relations or [],
        },
        ensure_ascii=False,
    )
    return json.dumps(
        {
            "modelVersion": reported_model,
            "candidates": [
                {"content": {"parts": [{"text": generated}]}}
            ],
        }
    ).encode()


def entity(
    entity_id: UUID,
    canonical_name: str,
    response_text: str,
) -> JudgeEntity:
    start = response_text.index(canonical_name)
    return JudgeEntity(
        entity_id=entity_id,
        canonical_name=canonical_name,
        mentions=[
            MentionSpan(
                start=start,
                end=start + len(canonical_name),
                text=canonical_name,
            )
        ],
    )


def make_judge(
    response_body: bytes,
    *,
    timeout_seconds: float = 12.5,
    error: Exception | None = None,
) -> tuple[GeminiRankingJudge, FakeTransport]:
    transport = FakeTransport(response_body, error=error)
    judge = GeminiRankingJudge(
        api_key="test-api-key",
        model="gemini-test-model",
        endpoint="https://gemini.test/v1beta/models",
        timeout_seconds=timeout_seconds,
        transport=transport,
    )
    return judge, transport


def test_gemini_request_contains_context_and_ranking_schema() -> None:
    response_text = "1. Salesforce\n2. HubSpot"
    judge, transport = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(SALESFORCE_ID),
                    "position": 1,
                    "evidence_text": "1. Salesforce",
                },
                {
                    "entity_id": str(HUBSPOT_ID),
                    "position": 2,
                    "evidence_text": "2. HubSpot",
                },
            ]
        )
    )

    judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[
            entity(SALESFORCE_ID, "Salesforce", response_text),
            entity(HUBSPOT_ID, "HubSpot", response_text),
        ],
    )

    assert transport.endpoint == (
        "https://gemini.test/v1beta/models/gemini-test-model:generateContent"
    )
    assert transport.headers == {
        "Content-Type": "application/json",
        "x-goog-api-key": "test-api-key",
    }
    assert transport.timeout_seconds == 12.5
    assert transport.body is not None

    request = json.loads(transport.body)
    prompt = request["contents"][0]["parts"][0]["text"]
    assert "Qual CRM devo escolher?" in prompt
    assert response_text.replace("\n", "\\n") in prompt
    assert '"language": "pt-BR"' in prompt
    assert str(SALESFORCE_ID) in prompt
    assert '"canonical_name": "Salesforce"' in prompt
    assert '"text": "Salesforce"' in prompt
    assert "no external knowledge" in prompt
    assert "partial ranking" in prompt
    assert "does not imply a global rank" in prompt

    generation_config = request["generationConfig"]
    assert generation_config["temperature"] == 0
    assert generation_config["responseMimeType"] == "application/json"
    schema = generation_config["responseSchema"]
    assert schema["required"] == ["decisions", "relations"]
    decision_schema = schema["properties"]["decisions"]["items"]
    assert decision_schema["required"] == [
        "entity_id",
        "position",
        "evidence_text",
    ]
    assert decision_schema["properties"]["position"]["minimum"] == 1
    relation_schema = schema["properties"]["relations"]["items"]
    assert relation_schema["required"] == [
        "ahead_entity_id",
        "behind_entity_id",
        "evidence_text",
    ]
    assert "additionalProperties" not in schema
    assert "additionalProperties" not in decision_schema


def test_gemini_localizes_absolute_and_relative_evidence() -> None:
    response_text = "1. Salesforce\n2. HubSpot. Salesforce fica à frente de HubSpot."
    relative_text = "Salesforce fica à frente de HubSpot."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(SALESFORCE_ID),
                    "position": 1,
                    "evidence_text": "1. Salesforce",
                },
                {
                    "entity_id": str(HUBSPOT_ID),
                    "position": 2,
                    "evidence_text": "2. HubSpot",
                },
            ],
            [
                {
                    "ahead_entity_id": str(SALESFORCE_ID),
                    "behind_entity_id": str(HUBSPOT_ID),
                    "evidence_text": relative_text,
                }
            ],
        )
    )

    result = judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[
            entity(SALESFORCE_ID, "Salesforce", response_text),
            entity(HUBSPOT_ID, "HubSpot", response_text),
        ],
    )

    assert result.decisions[0].position == 1
    assert result.decisions[0].evidence[0].text == "1. Salesforce"
    relation = result.relations[0]
    assert relation.ahead_entity_id == SALESFORCE_ID
    assert relation.behind_entity_id == HUBSPOT_ID
    evidence = relation.evidence[0]
    assert response_text[evidence.start : evidence.end] == relative_text
    assert result.execution.provider == "gemini"
    assert result.execution.requested_model == "gemini-test-model"
    assert result.execution.reported_model == "gemini-reported-model"
    assert result.execution.prompt_version == judge.PROMPT_VERSION


def test_gemini_supports_partial_relation_without_absolute_positions() -> None:
    response_text = "Salesforce fica à frente de HubSpot."
    relation_text = response_text
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(SALESFORCE_ID),
                    "position": None,
                    "evidence_text": "",
                },
                {
                    "entity_id": str(HUBSPOT_ID),
                    "position": None,
                    "evidence_text": "",
                },
            ],
            [
                {
                    "ahead_entity_id": str(SALESFORCE_ID),
                    "behind_entity_id": str(HUBSPOT_ID),
                    "evidence_text": relation_text,
                }
            ],
        )
    )

    result = judge.judge(
        query="Compare os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=[
            entity(SALESFORCE_ID, "Salesforce", response_text),
            entity(HUBSPOT_ID, "HubSpot", response_text),
        ],
    )

    assert [decision.position for decision in result.decisions] == [None, None]
    assert len(result.relations) == 1


@pytest.mark.parametrize(
    "response_body",
    [
        b"not-json",
        json.dumps({"candidates": []}).encode(),
        json.dumps(
            {
                "candidates": [
                    {"content": {"parts": [{"text": "not-json"}]}}
                ]
            }
        ).encode(),
    ],
)
def test_invalid_gemini_structured_output_fails_visibly(
    response_body: bytes,
) -> None:
    judge, _ = make_judge(response_body)

    with pytest.raises(GeminiRankingJudgeStructuredOutputError):
        judge.judge(
            query="Qual CRM devo escolher?",
            response_text="1. HubSpot",
            language="pt-BR",
            entities=[entity(HUBSPOT_ID, "HubSpot", "1. HubSpot")],
        )


def test_invalid_or_ambiguous_evidence_is_rejected() -> None:
    response_text = "1. HubSpot. 1. HubSpot."
    cases = [
        ("2. Salesforce", "literal"),
        ("1. HubSpot", "ambiguous"),
    ]
    for evidence_text, message in cases:
        judge, _ = make_judge(
            provider_response(
                [
                    {
                        "entity_id": str(HUBSPOT_ID),
                        "position": 1,
                        "evidence_text": evidence_text,
                    }
                ]
            )
        )
        with pytest.raises(GeminiRankingJudgeEvidenceError, match=message):
            judge.judge(
                query="Qual CRM devo escolher?",
                response_text=response_text,
                language="pt-BR",
                entities=[entity(HUBSPOT_ID, "HubSpot", response_text)],
            )


def test_unranked_decision_must_have_empty_evidence() -> None:
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "position": None,
                    "evidence_text": "HubSpot",
                }
            ]
        )
    )

    with pytest.raises(GeminiRankingJudgeEvidenceError, match="must not"):
        judge.judge(
            query="Compare os CRMs.",
            response_text="HubSpot é popular.",
            language="pt-BR",
            entities=[entity(HUBSPOT_ID, "HubSpot", "HubSpot é popular.")],
        )


def test_provider_and_timeout_errors_are_not_neutralized() -> None:
    response_text = "HubSpot é popular."
    provider_judge, _ = make_judge(
        b"",
        error=GeminiRankingJudgeProviderError("provider failed"),
    )
    timeout_judge, _ = make_judge(
        b"",
        error=GeminiRankingJudgeTimeoutError("timed out"),
    )

    for judge, error_type in [
        (provider_judge, GeminiRankingJudgeProviderError),
        (timeout_judge, GeminiRankingJudgeTimeoutError),
    ]:
        with pytest.raises(error_type):
            judge.judge(
                query="Compare os CRMs.",
                response_text=response_text,
                language="pt-BR",
                entities=[entity(HUBSPOT_ID, "HubSpot", response_text)],
            )


def _normalized_and_mentions(response_text: str):
    body = json.dumps(
        {
            "modelVersion": "gemini-reported-model",
            "candidates": [
                {"content": {"parts": [{"text": response_text}]}}
            ],
        }
    ).encode()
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
            outcome="RESPONSE",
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


def test_ranking_analyzer_composes_absolute_and_relative_observations() -> None:
    response_text = (
        "1. Salesforce\n2. HubSpot. Salesforce fica à frente de HubSpot."
    )
    normalized, mentions = _normalized_and_mentions(response_text)
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "position": 2,
                    "evidence_text": "2. HubSpot",
                },
                {
                    "entity_id": str(SALESFORCE_ID),
                    "position": 1,
                    "evidence_text": "1. Salesforce",
                },
            ],
            [
                {
                    "ahead_entity_id": str(SALESFORCE_ID),
                    "behind_entity_id": str(HUBSPOT_ID),
                    "evidence_text": "Salesforce fica à frente de HubSpot.",
                }
            ],
        )
    )

    result = RankingAnalyzer(judge).analyze(
        "Qual CRM devo escolher?",
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    assert result.text_available is True
    assert result.run_id == RUN_ID
    assert result.normalization_id == NORMALIZATION_ID
    assert {item.entity_id for item in result.entities} == {
        HUBSPOT_ID,
        SALESFORCE_ID,
    }
    assert next(
        item for item in result.entities if item.entity_id == SALESFORCE_ID
    ).position == 1
    assert len(result.relations) == 1
    assert result.relations[0].ahead_entity_id == SALESFORCE_ID
    assert result.judge == "ranking-judge"
    assert result.judge_version == "1.0.0"
    assert result.provider == "gemini"
    assert result.requested_model == "gemini-test-model"
    assert result.reported_model == "gemini-reported-model"
    assert result.prompt_version == judge.PROMPT_VERSION


def test_ranking_analyzer_rejects_invalid_relation_references() -> None:
    response_text = "Salesforce fica à frente de HubSpot."
    normalized, mentions = _normalized_and_mentions(response_text)
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "position": None,
                    "evidence_text": "",
                },
                {
                    "entity_id": str(SALESFORCE_ID),
                    "position": None,
                    "evidence_text": "",
                },
            ],
            [
                {
                    "ahead_entity_id": str(UNKNOWN_ID),
                    "behind_entity_id": str(HUBSPOT_ID),
                    "evidence_text": response_text,
                }
            ],
        )
    )

    with pytest.raises(ValueError, match="Unknown ahead"):
        RankingAnalyzer(judge).analyze(
            "Compare os CRMs.",
            normalized,
            mentions,
        )


def test_same_gemini_input_and_stub_response_are_deterministic() -> None:
    response_text = "Salesforce fica à frente de HubSpot."
    response_body = provider_response(
        [
            {
                "entity_id": str(HUBSPOT_ID),
                "position": None,
                "evidence_text": "",
            },
            {
                "entity_id": str(SALESFORCE_ID),
                "position": None,
                "evidence_text": "",
            },
        ],
        [
            {
                "ahead_entity_id": str(SALESFORCE_ID),
                "behind_entity_id": str(HUBSPOT_ID),
                "evidence_text": response_text,
            }
        ],
    )
    entities = [
        entity(SALESFORCE_ID, "Salesforce", response_text),
        entity(HUBSPOT_ID, "HubSpot", response_text),
    ]
    first_judge, _ = make_judge(response_body)
    second_judge, _ = make_judge(response_body)

    first = first_judge.judge(
        query="Compare os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=entities,
    )
    second = second_judge.judge(
        query="Compare os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=entities,
    )

    assert first == second


def test_gemini_real_ranking_partial_pipeline_is_opt_in() -> None:
    api_key = os.getenv("GEMINI_RANKING_JUDGE_API_KEY") or os.getenv(
        "GEMINI_API_KEY"
    )
    model = os.getenv("GEMINI_RANKING_JUDGE_MODEL")
    if not api_key or not model:
        pytest.skip(
            "Set GEMINI_RANKING_JUDGE_API_KEY/GEMINI_RANKING_JUDGE_MODEL"
        )

    query = "Qual CRM você recomenda?"
    response_text = (
        "HubSpot é uma boa alternativa e Salesforce também é forte, mas para "
        "este cenário minha primeira escolha seria Pipedrive. Entre HubSpot e "
        "Salesforce, eu colocaria Salesforce à frente."
    )
    normalized, _ = _normalized_and_mentions(response_text)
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
    )
    judge = GeminiRankingJudge(
        api_key=api_key,
        model=model,
        timeout_seconds=30.0,
    )

    result = RankingAnalyzer(judge).analyze(
        query,
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    print("\n=== Gemini real ranking pipeline: normalized probe ===")
    print(normalized.model_dump_json(indent=2))
    print("\n=== Gemini real ranking pipeline: entity mentions ===")
    print(mentions.model_dump_json(indent=2))
    print("\n=== Gemini real ranking pipeline: ranking analysis ===")
    print(result.model_dump_json(indent=2))

    assert result.text_available is True
    assert {item.entity_id for item in result.entities} == {
        HUBSPOT_ID,
        SALESFORCE_ID,
        UNKNOWN_ID,
    }
    pipedrive = next(item for item in result.entities if item.entity_id == UNKNOWN_ID)
    assert pipedrive.position == 1
    assert any(
        relation.ahead_entity_id == SALESFORCE_ID
        and relation.behind_entity_id == HUBSPOT_ID
        for relation in result.relations
    )
    assert result.judge == "ranking-judge"
    assert result.judge_version == "1.0.0"
    assert result.provider == "gemini"
    assert result.requested_model == model
    assert result.reported_model is not None
    assert result.prompt_version == judge.PROMPT_VERSION
