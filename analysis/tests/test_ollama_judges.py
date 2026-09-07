from __future__ import annotations

import json
from uuid import UUID

from agent_visibility_analysis.probe_analysis.model import (
    JudgeEntity,
    MentionSpan,
    PerceptionPolarity,
    RecommendationDecision,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.ollama_perception import (
    OllamaPerceptionJudge,
)
from agent_visibility_analysis.probe_analysis.ollama_ranking import (
    OllamaRankingJudge,
)
from agent_visibility_analysis.probe_analysis.ollama_recommendation import (
    OllamaRecommendationJudge,
)

HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


class FakeOllamaTransport:
    def __init__(self, response: dict[str, object]) -> None:
        self.response = response
        self.endpoint: str | None = None
        self.body: bytes | None = None

    def post(
        self,
        *,
        endpoint: str,
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        self.endpoint = endpoint
        self.body = body
        return json.dumps(self.response).encode("utf-8")


def entity(entity_id: UUID, name: str, text: str) -> JudgeEntity:
    start = text.index(name)
    return JudgeEntity(
        entity_id=entity_id,
        canonical_name=name,
        mentions=[
            MentionSpan(
                start=start,
                end=start + len(name),
                text=name,
            )
        ],
    )


def test_ollama_recommendation_uses_structured_output_and_execution_metadata() -> None:
    response_text = "Para este cenário eu escolheria HubSpot."
    transport = FakeOllamaTransport(
        {
            "model": "qwen2.5:1.5b",
            "response": json.dumps(
                {
                    "decisions": [
                        {
                            "entity_id": str(HUBSPOT_ID),
                            "decision": "RECOMMENDED",
                            "strength": "PRIMARY",
                            "evidence_text": response_text,
                        }
                    ]
                }
            ),
        }
    )
    judge = OllamaRecommendationJudge(
        model="qwen2.5:1.5b",
        transport=transport,
    )

    result = judge.judge(
        query="Qual CRM devo escolher?",
        response_text=response_text,
        language="pt-BR",
        entities=[entity(HUBSPOT_ID, "HubSpot", response_text)],
    )

    assert result.decisions[0].decision is RecommendationDecision.RECOMMENDED
    assert result.decisions[0].strength is RecommendationStrength.PRIMARY
    assert result.decisions[0].evidence[0].text == response_text
    assert result.execution.provider == "ollama"
    assert result.execution.requested_model == "qwen2.5:1.5b"
    assert result.execution.reported_model == "qwen2.5:1.5b"
    assert transport.endpoint == "http://127.0.0.1:11434/api/generate"
    request = json.loads(transport.body or b"{}")
    assert request["model"] == "qwen2.5:1.5b"
    assert request["stream"] is False
    assert request["format"]["type"] == "object"


def test_ollama_perception_localizes_literal_evidence() -> None:
    response_text = "HubSpot é fácil de usar."
    transport = FakeOllamaTransport(
        {
            "model": "qwen2.5:1.5b",
            "response": json.dumps(
                {
                    "entities": [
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
                }
            ),
        }
    )
    result = OllamaPerceptionJudge(
        model="qwen2.5:1.5b",
        transport=transport,
    ).judge(
        query="Descreva o CRM.",
        response_text=response_text,
        language="pt-BR",
        entities=[entity(HUBSPOT_ID, "HubSpot", response_text)],
    )

    perception = result.entities[0].perceptions[0]
    assert perception.polarity is PerceptionPolarity.POSITIVE
    assert response_text[perception.start : perception.end] == perception.text


def test_ollama_ranking_preserves_relative_relation() -> None:
    response_text = "Salesforce fica à frente de HubSpot."
    transport = FakeOllamaTransport(
        {
            "model": "qwen2.5:1.5b",
            "response": json.dumps(
                {
                    "decisions": [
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
                    "relations": [
                        {
                            "ahead_entity_id": str(SALESFORCE_ID),
                            "behind_entity_id": str(HUBSPOT_ID),
                            "evidence_text": response_text,
                        }
                    ],
                }
            ),
        }
    )
    result = OllamaRankingJudge(
        model="qwen2.5:1.5b",
        transport=transport,
    ).judge(
        query="Compare os CRMs.",
        response_text=response_text,
        language="pt-BR",
        entities=[
            entity(SALESFORCE_ID, "Salesforce", response_text),
            entity(HUBSPOT_ID, "HubSpot", response_text),
        ],
    )

    assert result.relations[0].ahead_entity_id == SALESFORCE_ID
    assert result.relations[0].behind_entity_id == HUBSPOT_ID
    assert result.execution.provider == "ollama"
