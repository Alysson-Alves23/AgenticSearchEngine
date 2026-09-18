from __future__ import annotations

import json
import os
from collections.abc import Mapping
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import UUID

import pytest

from agent_visibility_analysis.normalization.model import ProbeEvidence
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.gemini_recommendation import (
    GeminiRecommendationJudge,
    GeminiRecommendationJudgeEvidenceError,
    GeminiRecommendationJudgeProviderError,
    GeminiRecommendationJudgeStructuredOutputError,
    GeminiRecommendationJudgeTimeoutError,
    RecommendationJudgeTransport,
    UrllibRecommendationJudgeTransport,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    JudgeEntity,
    MentionSpan,
    RecommendationDecision,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.recommendation import (
    InvalidRecommendationJudgeResult,
    RecommendationAnalyzer,
)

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
        headers: dict[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        self.endpoint = endpoint
        self.headers = headers
        self.body = body
        self.timeout_seconds = timeout_seconds
        if self.error is not None:
            raise self.error
        return self.response_body


class RecordingTransport:
    """Real HTTP transport wrapper used only for opt-in smoke diagnostics."""

    def __init__(self) -> None:
        self._transport: RecommendationJudgeTransport = (
            UrllibRecommendationJudgeTransport()
        )
        self.endpoint: str | None = None
        self.headers: dict[str, str] | None = None
        self.body: bytes | None = None
        self.response_body: bytes | None = None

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
        self.response_body = self._transport.post(
            endpoint=endpoint,
            headers=headers,
            body=body,
            timeout_seconds=timeout_seconds,
        )
        return self.response_body


def provider_response(
    decisions: list[dict[str, str]],
    *,
    reported_model: str = "gemini-reported-model",
) -> bytes:
    generated = json.dumps(
        {"decisions": decisions},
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


def make_judge(
    response_body: bytes,
    *,
    timeout_seconds: float = 12.5,
    error: Exception | None = None,
) -> tuple[GeminiRecommendationJudge, FakeTransport]:
    transport = FakeTransport(response_body, error=error)
    judge = GeminiRecommendationJudge(
        api_key="test-api-key",
        model="gemini-test-model",
        endpoint="https://gemini.test/v1beta/models",
        timeout_seconds=timeout_seconds,
        transport=transport,
    )
    return judge, transport


def test_gemini_request_contains_context_and_structured_schema() -> None:
    response_text = "Eu ficaria com HubSpot."
    judge, transport = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "decision": "RECOMMENDED",
                    "strength": "PRIMARY",
                    "evidence_text": response_text,
                }
            ]
        )
    )

    judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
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
    assert response_text in prompt
    assert '"language": "pt-BR"' in prompt
    assert str(HUBSPOT_ID) in prompt
    assert '"canonical_name": "HubSpot"' in prompt
    assert '"end": 22' in prompt
    assert '"start": 15' in prompt
    assert '"text": "HubSpot"' in prompt
    assert "Mere mention" in prompt
    assert "no external knowledge" in prompt

    generation_config = request["generationConfig"]
    assert generation_config["temperature"] == 0
    assert generation_config["responseMimeType"] == "application/json"
    schema = generation_config["responseSchema"]
    decision_schema = schema["properties"]["decisions"]["items"]
    assert decision_schema["required"] == [
        "entity_id",
        "decision",
        "strength",
        "evidence_text",
    ]
    assert decision_schema["properties"]["decision"]["enum"] == [
        "RECOMMENDED",
        "DISCOURAGED",
        "NEUTRAL",
        "UNCERTAIN",
    ]
    assert "additionalProperties" not in schema
    assert "additionalProperties" not in decision_schema


def test_gemini_translates_literal_evidence_to_exact_python_span() -> None:
    response_text = "Para este cenário eu escolheria HubSpot."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "decision": "RECOMMENDED",
                    "strength": "PRIMARY",
                    "evidence_text": "eu escolheria HubSpot",
                }
            ]
        )
    )

    result = judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
    )

    assert result.decisions[0].entity_id == HUBSPOT_ID
    assert result.decisions[0].decision is RecommendationDecision.RECOMMENDED
    assert result.decisions[0].strength is RecommendationStrength.PRIMARY
    evidence = result.decisions[0].evidence[0]
    assert response_text[evidence.start : evidence.end] == evidence.text
    assert evidence.text == "eu escolheria HubSpot"
    assert result.execution.provider == "gemini"
    assert result.execution.requested_model == "gemini-test-model"
    assert result.execution.reported_model == "gemini-reported-model"
    assert result.execution.prompt_version == judge.PROMPT_VERSION


def test_gemini_evidence_may_omit_markdown_emphasis_but_keeps_source_span() -> None:
    response_text = "Vá de **Speedio**."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "decision": "RECOMMENDED",
                    "strength": "PRIMARY",
                    "evidence_text": "Vá de Speedio.",
                }
            ]
        )
    )

    result = judge.judge(
        query="Qual plataforma devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[
            JudgeEntity(
                entity_id=HUBSPOT_ID,
                canonical_name="Speedio",
            )
        ],
    )

    evidence = result.decisions[0].evidence[0]
    assert evidence.text == response_text
    assert response_text[evidence.start : evidence.end] == response_text


def test_gemini_reflows_whitespace_but_persists_original_response_span() -> None:
    response_text = "Use Serasa,\nNeoway ou Prospecta. HubSpot."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "decision": "RECOMMENDED",
                    "strength": "PRIMARY",
                    "evidence_text": "Use Serasa, Neoway ou Prospecta.",
                }
            ]
        )
    )

    result = judge.judge(
        query="Qual ferramenta devo usar?",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
    )

    evidence = result.decisions[0].evidence[0]
    assert evidence.text == "Use Serasa,\nNeoway ou Prospecta."
    assert response_text[evidence.start : evidence.end] == evidence.text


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

    with pytest.raises(GeminiRecommendationJudgeStructuredOutputError):
        judge.judge(
            query="Qual CRM devo escolher?",
            response_text="HubSpot é popular.",
            language="pt-BR",
            entities=[hubspot_entity("HubSpot é popular.")],
        )


def test_missing_literal_evidence_is_rejected() -> None:
    response_text = "Eu escolheria HubSpot."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "decision": "RECOMMENDED",
                    "strength": "PRIMARY",
                    "evidence_text": "Eu escolheria Salesforce",
                }
            ]
        )
    )

    with pytest.raises(GeminiRecommendationJudgeEvidenceError, match="literal"):
        judge.judge(
            query="Qual CRM devo escolher?",
            response_text=response_text,
            language="pt-BR",
            entities=[hubspot_entity(response_text)],
        )


def test_ambiguous_literal_evidence_is_rejected() -> None:
    response_text = "HubSpot é popular. HubSpot é conhecida."
    judge, _ = make_judge(
        provider_response(
            [
                {
                    "entity_id": str(HUBSPOT_ID),
                    "decision": "NEUTRAL",
                    "strength": "NONE",
                    "evidence_text": "HubSpot",
                }
            ]
        )
    )

    with pytest.raises(GeminiRecommendationJudgeEvidenceError, match="ambiguous"):
        judge.judge(
            query="Qual CRM devo escolher?",
            response_text=response_text,
            language="pt-BR",
            entities=[hubspot_entity(response_text)],
        )


def test_transport_provider_error_and_timeout_are_not_neutralized() -> None:
    response_text = "HubSpot é popular."
    provider_judge, _ = make_judge(
        b"",
        error=GeminiRecommendationJudgeProviderError("provider failed"),
    )
    timeout_judge, _ = make_judge(
        b"",
        error=GeminiRecommendationJudgeTimeoutError("timed out"),
    )

    for judge, error_type in [
        (provider_judge, GeminiRecommendationJudgeProviderError),
        (timeout_judge, GeminiRecommendationJudgeTimeoutError),
    ]:
        with pytest.raises(error_type):
            judge.judge(
                query="Qual CRM devo escolher?",
                response_text=response_text,
                language="pt-BR",
                entities=[hubspot_entity(response_text)],
            )


def test_http_error_preserves_provider_message_without_api_key() -> None:
    error = HTTPError(
        "https://gemini.test/v1beta/models/gemini-test-model:generateContent",
        400,
        "Bad Request",
        hdrs=None,
        fp=BytesIO(
            json.dumps(
                {
                    "error": {
                        "message": "Invalid JSON field responseFormat",
                    }
                }
            ).encode()
        ),
    )
    transport = UrllibRecommendationJudgeTransport()

    with (
        patch(
            "agent_visibility_analysis.probe_analysis.gemini_transport.urlopen",
            side_effect=error,
        ),
        pytest.raises(
            GeminiRecommendationJudgeProviderError,
            match="Invalid JSON field responseFormat",
        ),
    ):
        transport.post(
            endpoint="https://gemini.test/v1beta/models/gemini-test-model:generateContent",
            headers={"x-goog-api-key": "not-printed"},
            body=b"{}",
            timeout_seconds=1.0,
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


def test_analyzer_rejects_unknown_missing_duplicate_and_incompatible_judge_data():
    response_text = "HubSpot é popular."
    normalized, mentions = _normalized_and_mentions(response_text)
    cases = [
        [
            {
                "entity_id": str(UNKNOWN_ID),
                "decision": "NEUTRAL",
                "strength": "NONE",
                "evidence_text": response_text,
            }
        ],
        [],
        [
            {
                "entity_id": str(HUBSPOT_ID),
                "decision": "NEUTRAL",
                "strength": "NONE",
                "evidence_text": response_text,
            },
            {
                "entity_id": str(HUBSPOT_ID),
                "decision": "NEUTRAL",
                "strength": "NONE",
                "evidence_text": response_text,
            },
        ],
        [
            {
                "entity_id": str(HUBSPOT_ID),
                "decision": "RECOMMENDED",
                "strength": "NONE",
                "evidence_text": response_text,
            }
        ],
    ]

    for decisions in cases:
        judge, _ = make_judge(provider_response(decisions))
        with pytest.raises(InvalidRecommendationJudgeResult):
            RecommendationAnalyzer(judge).analyze(
                "Qual CRM devo escolher?",
                normalized,
                mentions,
            )


def test_same_gemini_input_and_stub_response_are_deterministic() -> None:
    response_text = "Eu escolheria HubSpot."
    response_body = provider_response(
        [
            {
                "entity_id": str(HUBSPOT_ID),
                "decision": "RECOMMENDED",
                "strength": "PRIMARY",
                "evidence_text": response_text,
            }
        ]
    )
    entities = [hubspot_entity(response_text)]
    first_judge, _ = make_judge(response_body)
    second_judge, _ = make_judge(response_body)

    first = first_judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=entities,
    )
    second = second_judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=entities,
    )

    assert first == second


def test_gemini_real_integration_is_opt_in() -> None:
    api_key = os.getenv("GEMINI_RECOMMENDATION_JUDGE_API_KEY") or os.getenv(
        "GEMINI_API_KEY"
    )
    model = os.getenv("GEMINI_RECOMMENDATION_JUDGE_MODEL")
    if not api_key or not model:
        pytest.skip(
            "Set GEMINI_RECOMMENDATION_JUDGE_API_KEY/GEMINI_RECOMMENDATION_JUDGE_MODEL"
        )

    response_text = "Para este cenário eu escolheria HubSpot."
    transport = RecordingTransport()
    judge = GeminiRecommendationJudge(
        api_key=api_key,
        model=model,
        timeout_seconds=30.0,
        transport=transport,
    )
    result = judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[hubspot_entity(response_text)],
    )

    request_payload = json.loads(transport.body or b"{}")
    safe_headers = {
        name: "<redacted>" if name.lower() == "x-goog-api-key" else value
        for name, value in (transport.headers or {}).items()
    }
    print("\n=== Gemini real judge: request ===")
    print(
        json.dumps(
            {
                "endpoint": transport.endpoint,
                "headers": safe_headers,
                "body": request_payload,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print("\n=== Gemini real judge: raw response ===")
    print((transport.response_body or b"").decode("utf-8"))
    print("\n=== Gemini real judge: translated result ===")
    print(result.model_dump_json(indent=2))
    print("\n=== Gemini real judge: metadata ===")
    print(
        json.dumps(
            {
                "judge": judge.NAME,
                "judge_version": judge.VERSION,
                "provider": judge.PROVIDER,
                "requested_model": judge.REQUESTED_MODEL,
                "reported_model": result.execution.reported_model,
                "prompt_version": judge.PROMPT_VERSION,
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    assert len(result.decisions) == 1
    assert result.decisions[0].entity_id == HUBSPOT_ID
    assert result.decisions[0].evidence[0].text


def test_gemini_real_analyzer_pipeline_is_opt_in() -> None:
    api_key = os.getenv("GEMINI_RECOMMENDATION_JUDGE_API_KEY") or os.getenv(
        "GEMINI_API_KEY"
    )
    model = os.getenv("GEMINI_RECOMMENDATION_JUDGE_MODEL")
    if not api_key or not model:
        pytest.skip(
            "Set GEMINI_RECOMMENDATION_JUDGE_API_KEY/GEMINI_RECOMMENDATION_JUDGE_MODEL"
        )

    query = "Qual CRM devo escolher?"
    response_text = (
        "HubSpot é popular, mas para esse cenário eu escolheria Salesforce."
    )
    normalized, mentions = _normalized_and_mentions(response_text)
    judge = GeminiRecommendationJudge(
        api_key=api_key,
        model=model,
        timeout_seconds=30.0,
    )

    result = RecommendationAnalyzer(judge).analyze(
        query,
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    print("\n=== Gemini real pipeline: normalized probe ===")
    print(normalized.model_dump_json(indent=2))
    print("\n=== Gemini real pipeline: entity mentions ===")
    print(mentions.model_dump_json(indent=2))
    print("\n=== Gemini real pipeline: recommendation analysis ===")
    print(result.model_dump_json(indent=2))

    hubspot, salesforce = result.entities
    assert result.run_id == RUN_ID
    assert result.normalization_id == NORMALIZATION_ID
    assert result.text_available is True
    assert hubspot.entity_id == HUBSPOT_ID
    assert hubspot.decision is RecommendationDecision.NEUTRAL
    assert hubspot.strength is RecommendationStrength.NONE
    assert hubspot.explicitly_recommended is False
    assert hubspot.explicitly_discouraged is False
    assert salesforce.entity_id == SALESFORCE_ID
    assert salesforce.decision is RecommendationDecision.RECOMMENDED
    assert salesforce.strength is RecommendationStrength.PRIMARY
    assert salesforce.explicitly_recommended is True
    assert salesforce.explicitly_discouraged is False
    assert any(
        "escolheria Salesforce" in evidence.text
        for evidence in salesforce.evidence
    )
    assert result.judge == "recommendation-judge"
    assert result.judge_version == "1.0.0"
    assert result.provider == "gemini"
    assert result.requested_model == model
    assert result.reported_model is not None
    assert result.prompt_version == judge.PROMPT_VERSION
