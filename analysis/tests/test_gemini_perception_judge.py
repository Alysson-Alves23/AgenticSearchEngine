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
from agent_visibility_analysis.probe_analysis.gemini_perception import (
    GeminiPerceptionJudge,
    GeminiPerceptionJudgeEvidenceError,
    GeminiPerceptionJudgeStructuredOutputError,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    JudgeEntity,
    MentionSpan,
    PerceptionPolarity,
)
from agent_visibility_analysis.probe_analysis.perception import (
    PerceptionAnalyzer,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


class FakeTransport:
    def __init__(self, response_body: bytes) -> None:
        self.response_body = response_body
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
        return self.response_body


def provider_response(
    entities: list[dict[str, object]],
    *,
    reported_model: str = "gemini-perception-model",
) -> bytes:
    generated = json.dumps(
        {"entities": entities},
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


def hubspot_entity(response_text: str) -> JudgeEntity:
    start = response_text.index("HubSpot")
    return JudgeEntity(
        entity_id=HUBSPOT_ID,
        canonical_name="HubSpot",
        mentions=[
            MentionSpan(
                start=start,
                end=start + len("HubSpot"),
                text="HubSpot",
            )
        ],
    )


def make_judge(response_body: bytes) -> tuple[GeminiPerceptionJudge, FakeTransport]:
    transport = FakeTransport(response_body)
    judge = GeminiPerceptionJudge(
        api_key="test-api-key",
        model="gemini-test-model",
        endpoint="https://gemini.test/v1beta/models",
        timeout_seconds=12.5,
        transport=transport,
    )
    return judge, transport


def test_gemini_perception_request_contains_context_and_schema() -> None:
    response_text = "HubSpot é fácil de usar."
    judge, transport = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "perceptions": [
                        {
                            "polarity": "POSITIVE",
                            "evidence_text": "fácil de usar",
                        }
                    ],
                }
            ]
        )
    )

    judge.judge(
        query="Descreva os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
    )

    assert transport.endpoint == (
        "https://gemini.test/v1beta/models/gemini-test-model:generateContent"
    )
    assert transport.timeout_seconds == 12.5
    assert transport.body is not None
    request = json.loads(transport.body)
    prompt = request["contents"][0]["parts"][0]["text"]
    assert "Descreva os CRMs." in prompt
    assert response_text in prompt
    assert '"language": "pt-BR"' in prompt
    assert str(HUBSPOT_ID) in prompt
    assert '"canonical_name": "HubSpot"' in prompt
    assert "Do not create categories" in prompt
    assert "Do not convert recommendation" in prompt

    generation_config = request["generationConfig"]
    assert generation_config["temperature"] == 0
    assert generation_config["responseMimeType"] == "application/json"
    schema = generation_config["responseSchema"]
    entity_schema = schema["properties"]["entities"]["items"]
    perception_schema = entity_schema["properties"]["perceptions"]["items"]
    assert perception_schema["properties"]["polarity"]["enum"] == [
        "POSITIVE",
        "NEGATIVE",
        "MIXED",
        "NEUTRAL",
    ]
    assert "additionalProperties" not in schema
    assert "additionalProperties" not in entity_schema
    assert "additionalProperties" not in perception_schema


def test_gemini_perception_localizes_literal_evidence() -> None:
    response_text = "HubSpot é fácil de usar e possui excelente integração."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "perceptions": [
                        {
                            "polarity": "POSITIVE",
                            "evidence_text": "fácil de usar",
                        },
                        {
                            "polarity": "POSITIVE",
                            "evidence_text": "excelente integração",
                        },
                    ],
                }
            ]
        )
    )

    result = judge.judge(
        query="Descreva os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
    )

    assert result.execution.provider == "gemini"
    assert result.execution.requested_model == "gemini-test-model"
    assert result.execution.reported_model == "gemini-perception-model"
    assert result.execution.prompt_version == judge.PROMPT_VERSION
    assert [
        (item.text, item.polarity)
        for item in result.entities[0].perceptions
    ] == [
        ("fácil de usar", PerceptionPolarity.POSITIVE),
        ("excelente integração", PerceptionPolarity.POSITIVE),
    ]
    for item in result.entities[0].perceptions:
        assert response_text[item.start : item.end] == item.text


def test_gemini_perception_allows_zero_perceptions() -> None:
    response_text = "HubSpot aparece entre as opções avaliadas."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "perceptions": [],
                }
            ]
        )
    )

    result = judge.judge(
        query="Descreva os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
    )

    assert result.entities[0].perceptions == []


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
def test_gemini_perception_invalid_structured_output_is_rejected(
    response_body: bytes,
) -> None:
    judge, _ = make_judge(response_body)

    with pytest.raises(GeminiPerceptionJudgeStructuredOutputError):
        judge.judge(
            query="Descreva os CRMs.",
            response_text="HubSpot é fácil de usar.",
            language="pt-BR",
            entities=[hubspot_entity("HubSpot é fácil de usar.")],
        )


def test_gemini_perception_missing_or_ambiguous_evidence_is_rejected() -> None:
    response_text = "HubSpot é fácil de usar."
    missing_judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "perceptions": [
                        {
                            "polarity": "POSITIVE",
                            "evidence_text": "fácil de configurar",
                        }
                    ],
                }
            ]
        )
    )
    ambiguous_text = "HubSpot é fácil. HubSpot é popular."
    ambiguous_judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "perceptions": [
                        {
                            "polarity": "NEUTRAL",
                            "evidence_text": "HubSpot",
                        }
                    ],
                }
            ]
        )
    )

    with pytest.raises(GeminiPerceptionJudgeEvidenceError, match="literal"):
        missing_judge.judge(
            query="Descreva os CRMs.",
            response_text=response_text,
            language="pt-BR",
            entities=[hubspot_entity(response_text)],
        )
    with pytest.raises(GeminiPerceptionJudgeEvidenceError, match="ambiguous"):
        ambiguous_judge.judge(
            query="Descreva os CRMs.",
            response_text=ambiguous_text,
            language="pt-BR",
            entities=[hubspot_entity(ambiguous_text)],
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
                )
            ],
        ),
    )
    return normalized, mentions


def test_gemini_real_perception_integration_is_opt_in() -> None:
    api_key = os.getenv("GEMINI_PERCEPTION_JUDGE_API_KEY") or os.getenv(
        "GEMINI_API_KEY"
    )
    model = os.getenv("GEMINI_PERCEPTION_JUDGE_MODEL") or os.getenv(
        "GEMINI_RECOMMENDATION_JUDGE_MODEL"
    )
    if not api_key or not model:
        pytest.skip(
            "Set GEMINI_PERCEPTION_JUDGE_API_KEY/GEMINI_PERCEPTION_JUDGE_MODEL"
        )

    response_text = (
        "HubSpot é fácil de usar e possui excelente integração, "
        "mas o atendimento ao cliente deixa a desejar."
    )
    normalized, mentions = _normalized_and_mentions(response_text)
    judge = GeminiPerceptionJudge(
        api_key=api_key,
        model=model,
        timeout_seconds=30.0,
    )
    result = PerceptionAnalyzer(judge).analyze(
        "Descreva os CRMs.",
        normalized,
        mentions,
    )

    print("\n=== Gemini real perception: normalized probe ===")
    print(normalized.model_dump_json(indent=2))
    print("\n=== Gemini real perception: entity mentions ===")
    print(mentions.model_dump_json(indent=2))
    print("\n=== Gemini real perception: analysis ===")
    print(result.model_dump_json(indent=2))

    perceptions = result.entities[0].perceptions
    positive = [
        item.text
        for item in perceptions
        if item.polarity is PerceptionPolarity.POSITIVE
    ]
    negative = [
        item.text
        for item in perceptions
        if item.polarity is PerceptionPolarity.NEGATIVE
    ]
    assert any("fácil de usar" in text for text in positive)
    assert any("excelente integração" in text for text in positive)
    assert any("atendimento" in text for text in negative)
    assert result.judge == "perception-judge"
    assert result.judge_version == "1.0.0"
    assert result.provider == "gemini"
    assert result.requested_model == model
    assert result.reported_model is not None
    assert result.prompt_version == judge.PROMPT_VERSION
