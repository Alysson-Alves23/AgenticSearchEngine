import pytest

from agent_visibility_analysis.normalization.gemini.generate_content import (
    GeminiGenerateContentNormalizer,
)


def test_normalizes_text_model_search_citations_and_supports() -> None:
    payload = {
        "modelVersion": "gemini-reported-model",
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "Parte 1"}, {"text": "\nParte 2"}]
                },
                "groundingMetadata": {
                    "webSearchQueries": ["consulta", "  ", 42],
                    "groundingChunks": [
                        {"web": {"uri": "https://one.example", "title": "One"}},
                        {"retrievedContext": {"text": "ignored"}},
                        {"web": {"uri": "  "}},
                        {"web": {"uri": "https://two.example"}},
                    ],
                    "groundingSupports": [
                        {
                            "segment": {
                                "startIndex": 0,
                                "endIndex": 7,
                                "text": "Parte 1",
                            },
                            "groundingChunkIndices": [0, 3, "ignored", True],
                        }
                    ],
                },
            }
        ],
    }

    result = GeminiGenerateContentNormalizer().normalize_response(payload)

    assert result.response is not None
    assert result.response.text == "Parte 1\nParte 2"
    assert [
        (citation.source_index, citation.url, citation.title)
        for citation in result.citations
    ] == [
        (0, "https://one.example", "One"),
        (3, "https://two.example", None),
    ]
    assert result.citation_supports[0].model_dump() == {
        "start_index": 0,
        "end_index": 7,
        "text": "Parte 1",
        "source_indices": [0, 3],
    }
    assert result.search.observed is True
    assert result.search.queries == ["consulta"]
    assert result.reported_model == "gemini-reported-model"


def test_unicode_support_indexes_follow_response_text_python_contract() -> None:
    response_text = "😀 HubSpot é fácil de usar."
    supported_text = "HubSpot é fácil"
    start = response_text.index(supported_text)
    payload = {
        "candidates": [
            {
                "content": {"parts": [{"text": response_text}]},
                "groundingMetadata": {
                    "groundingChunks": [
                        {"web": {"uri": "https://example.org"}}
                    ],
                    "groundingSupports": [
                        {
                            "segment": {
                                "startIndex": start,
                                "endIndex": start + len(supported_text),
                                "text": supported_text,
                            },
                            "groundingChunkIndices": [0],
                        }
                    ],
                },
            }
        ]
    }

    result = GeminiGenerateContentNormalizer().normalize_response(payload)

    normalized_support = result.citation_supports[0]
    assert normalized_support.start_index == start
    assert normalized_support.end_index == start + len(supported_text)
    assert response_text[
        normalized_support.start_index : normalized_support.end_index
    ] == normalized_support.text


def test_missing_grounding_is_a_valid_non_search_response() -> None:
    payload = {
        "modelVersion": "  ",
        "candidates": [{"content": {"parts": [{"text": "Resposta"}]}}],
    }

    result = GeminiGenerateContentNormalizer().normalize_response(payload)

    assert result.response is not None
    assert result.response.text == "Resposta"
    assert result.citations == []
    assert result.citation_supports == []
    assert result.search.observed is False
    assert result.search.queries == []
    assert result.reported_model is None


@pytest.mark.parametrize(
    "text",
    ["Olá 🔎 ç 你好", "A\n\nB"],
)
def test_preserves_unicode_and_line_breaks(text: str) -> None:
    payload = {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    result = GeminiGenerateContentNormalizer().normalize_response(payload)

    assert result.response is not None
    assert result.response.text == text


def test_search_entry_point_is_search_evidence() -> None:
    payload = {
        "candidates": [
            {
                "content": {"parts": [{"text": "Resposta"}]},
                "groundingMetadata": {
                    "searchEntryPoint": {"renderedContent": "<search>"}
                },
            }
        ]
    }

    result = GeminiGenerateContentNormalizer().normalize_response(payload)

    assert result.search.observed is True
    assert result.search.queries == []


def test_supports_keep_only_valid_web_source_indices() -> None:
    payload = {
        "candidates": [
            {
                "content": {"parts": [{"text": "Resposta"}]},
                "groundingMetadata": {
                    "groundingChunks": [
                        {"web": {"uri": "https://one.example"}},
                        {"retrievedContext": {"text": "arquivo"}},
                        {"web": {"uri": "https://two.example"}},
                    ],
                    "groundingSupports": [
                        {
                            "segment": {"text": "Resposta"},
                            "groundingChunkIndices": [0, 1, 2, -1, 999, True],
                        },
                        {},
                        "invalid",
                    ],
                },
            }
        ]
    }

    result = GeminiGenerateContentNormalizer().normalize_response(payload)

    assert len(result.citation_supports) == 1
    assert result.citation_supports[0].source_indices == [0, 2]


def test_rejects_multiple_candidates_instead_of_picking_first() -> None:
    payload = {
        "candidates": [
            {"content": {"parts": [{"text": "Primeiro"}]}},
            {"content": {"parts": [{"text": "Segundo"}]}},
        ]
    }

    with pytest.raises(ValueError, match="exactly one candidate"):
        GeminiGenerateContentNormalizer().normalize_response(payload)


def test_normalization_does_not_mutate_input_and_is_deterministic() -> None:
    payload = {
        "modelVersion": "gemini-test",
        "candidates": [
            {
                "content": {"parts": [{"text": "Resposta"}]},
                "groundingMetadata": {
                    "webSearchQueries": ["crm", "crm"],
                    "groundingChunks": [
                        {"web": {"uri": "https://example.org"}}
                    ],
                },
            }
        ],
        "futureField": {"ignored": True},
    }
    original = payload.copy()
    normalizer = GeminiGenerateContentNormalizer()

    first = normalizer.normalize_response(payload)
    second = normalizer.normalize_response(payload)

    assert payload == original
    assert first == second
    assert first.search.queries == ["crm", "crm"]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({}, "Gemini response has no candidates"),
        ({"candidates": []}, "Gemini response has no candidates"),
        ({"candidates": ["invalid"]}, "Gemini candidate is not an object"),
        (
            {"candidates": [{"content": {"parts": [{"inlineData": {}}]}}]},
            "Gemini response has no text parts",
        ),
    ],
)
def test_rejects_payloads_without_text_candidate(
    payload: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        GeminiGenerateContentNormalizer().normalize_response(payload)
