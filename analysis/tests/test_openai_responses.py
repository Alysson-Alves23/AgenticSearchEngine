import json
from pathlib import Path

import pytest

from agent_visibility_analysis.normalization.openai.responses import (
    OpenAiResponsesNormalizer,
)


def test_normalizes_contract_fixture_without_search() -> None:
    fixture = (
        Path(__file__).parents[2] / "contracts" / "fixtures" / "openai-response.json"
    )
    payload = json.loads(fixture.read_text(encoding="utf-8"))

    result = OpenAiResponsesNormalizer().normalize_response(payload)

    assert result.response is not None
    assert result.response.text == "Resposta de teste."
    assert result.reported_model == "fixture-model"
    assert result.citations == []
    assert result.citation_supports == []
    assert result.search.observed is False
    assert result.search.queries == []


def test_normalizes_text_search_citations_and_literal_supports() -> None:
    first = "HubSpot aparece em um relatório."
    second = " Salesforce também aparece."
    first_cited = "HubSpot"
    second_cited = "Salesforce"
    payload = {
        "id": "resp_test",
        "status": "completed",
        "model": "openai-reported-model",
        "output": [
            {
                "type": "web_search_call",
                "status": "completed",
                "action": {
                    "type": "search",
                    "queries": ["CRM report", "  ", 42],
                    "sources": [{"type": "url", "url": "https://one.example"}],
                },
            },
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": first,
                        "annotations": [
                            {
                                "type": "url_citation",
                                "start_index": 0,
                                "end_index": len(first_cited),
                                "url": "https://one.example",
                                "title": "One",
                            },
                            {"type": "file_citation", "file_id": "file_1"},
                        ],
                    },
                    {
                        "type": "output_text",
                        "text": second,
                        "annotations": [
                            {
                                "type": "url_citation",
                                "start_index": 1,
                                "end_index": 1 + len(second_cited),
                                "url": "https://two.example",
                                "title": "Two",
                            }
                        ],
                    },
                ],
            },
        ],
    }

    result = OpenAiResponsesNormalizer().normalize_response(payload)

    assert result.response is not None
    assert result.response.text == first + second
    assert [citation.model_dump() for citation in result.citations] == [
        {
            "source_index": 0,
            "url": "https://one.example",
            "title": "One",
        },
        {
            "source_index": 1,
            "url": "https://two.example",
            "title": "Two",
        },
    ]
    assert [support.model_dump() for support in result.citation_supports] == [
        {
            "start_index": 0,
            "end_index": len(first_cited),
            "text": first_cited,
            "source_indices": [0],
        },
        {
            "start_index": len(first) + 1,
            "end_index": len(first) + 1 + len(second_cited),
            "text": second_cited,
            "source_indices": [1],
        },
    ]
    assert result.search.observed is True
    assert result.search.queries == ["CRM report"]
    assert result.reported_model == "openai-reported-model"


def test_repeated_url_reuses_source_but_keeps_each_support() -> None:
    text = "HubSpot e Salesforce"
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": text,
                        "annotations": [
                            {
                                "type": "url_citation",
                                "start_index": 0,
                                "end_index": 7,
                                "url": "https://same.example",
                                "title": "Same",
                            },
                            {
                                "type": "url_citation",
                                "start_index": 10,
                                "end_index": len(text),
                                "url": "https://same.example",
                                "title": "Same",
                            },
                        ],
                    }
                ],
            }
        ],
    }

    result = OpenAiResponsesNormalizer().normalize_response(payload)

    assert len(result.citations) == 1
    assert [support.source_indices for support in result.citation_supports] == [
        [0],
        [0],
    ]
    assert result.search.observed is True


def test_web_search_call_without_citation_is_observed_but_not_invented() -> None:
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "web_search_call",
                "action": {
                    "type": "search",
                    "query": "deprecated single query",
                    "sources": [{"type": "url", "url": "https://uncited.example"}],
                },
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": "Resposta", "annotations": []}
                ],
            },
        ],
    }

    result = OpenAiResponsesNormalizer().normalize_response(payload)

    assert result.search.observed is True
    assert result.search.queries == ["deprecated single query"]
    assert result.citations == []
    assert result.citation_supports == []


def test_refusal_is_valid_response_without_text() -> None:
    payload = {
        "status": "completed",
        "model": "openai-reported-model",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "refusal", "refusal": "Cannot answer."}],
            }
        ],
    }

    result = OpenAiResponsesNormalizer().normalize_response(payload)

    assert result.response is None
    assert result.reported_model == "openai-reported-model"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"status": "incomplete", "output": []}, "not completed"),
        ({"status": "completed"}, "has no output"),
        ({"status": "completed", "output": []}, "no output text or refusal"),
        (
            {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Resposta",
                                "annotations": [
                                    {
                                        "type": "url_citation",
                                        "start_index": 0,
                                        "end_index": 99,
                                        "url": "https://example.org",
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
            "span is outside",
        ),
    ],
)
def test_rejects_incomplete_or_structurally_invalid_payloads(
    payload: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        OpenAiResponsesNormalizer().normalize_response(payload)


def test_normalization_is_deterministic_and_does_not_mutate_input() -> None:
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": "Olá 🔎", "annotations": []}
                ],
            }
        ],
        "future_field": {"ignored": True},
    }
    original = payload.copy()
    normalizer = OpenAiResponsesNormalizer()

    first = normalizer.normalize_response(payload)
    second = normalizer.normalize_response(payload)

    assert payload == original
    assert first == second
