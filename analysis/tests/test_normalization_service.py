import json
from uuid import UUID

import pytest

from agent_visibility_analysis.normalization.model import (
    NormalizationStatus,
    NormalizedResponse,
    NormalizedSearch,
    ProbeEvidence,
    ProviderNormalizationResult,
)
from agent_visibility_analysis.normalization.registry import (
    NormalizerNotFoundError,
    NormalizerRegistry,
)
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
ARTIFACT_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


class ProviderNeutralNormalizer:
    NAME = "provider-neutral-test"
    VERSION = "1.0.0"

    def normalize_response(
        self,
        payload: dict[str, object],
    ) -> ProviderNormalizationResult:
        return ProviderNormalizationResult(
            response=NormalizedResponse(text=str(payload["answer"])),
            search=NormalizedSearch(observed=False),
            reported_model="provider-reported-model",
        )


def evidence(
    body: bytes | None,
    *,
    provider: str = "gemini",
    surface: str = "generate-content",
    outcome: str = "RESPONSE",
    reported_model: str | None = "capture-model",
) -> ProbeEvidence:
    return ProbeEvidence(
        run_id=RUN_ID,
        provider=provider,
        surface=surface,
        requested_model="gemini-3-flash-preview",
        reported_model=reported_model,
        response_artifact_id=ARTIFACT_ID if body is not None else None,
        response_sha256="sha256-from-capture" if body is not None else None,
        response_body=body,
        outcome=outcome,
    )


def gemini_body(**payload: object) -> bytes:
    return json.dumps(
        {
            "modelVersion": "gemini-reported-model",
            "candidates": [
                {
                    "content": {"parts": [{"text": "Resposta"}]},
                    "groundingMetadata": {
                        "webSearchQueries": ["consulta"],
                        "groundingChunks": [
                            {"web": {"uri": "https://example.org"}}
                        ],
                        "groundingSupports": [
                            {
                                "segment": {"text": "Resposta"},
                                "groundingChunkIndices": [0],
                            }
                        ],
                    },
                }
            ],
            **payload,
        }
    ).encode()


def test_normalizes_complete_probe_and_preserves_capture_and_provider_facts() -> None:
    normalized = ProbeNormalizationService().normalize(evidence(gemini_body()))

    assert normalized.status is NormalizationStatus.NORMALIZED
    assert normalized.schema_version == "1.0"
    assert normalized.run_id == RUN_ID
    assert normalized.target.provider == "gemini"
    assert normalized.target.surface == "generate-content"
    assert normalized.target.requested_model == "gemini-3-flash-preview"
    assert normalized.target.reported_model == "gemini-reported-model"
    assert normalized.response is not None
    assert normalized.response.text == "Resposta"
    assert normalized.citations[0].url == "https://example.org"
    assert normalized.citation_supports[0].source_indices == [0]
    assert normalized.search.observed is True
    assert normalized.provenance.response_artifact_id == ARTIFACT_ID
    assert normalized.provenance.response_sha256 == "sha256-from-capture"
    assert normalized.provenance.normalizer == "gemini-generate-content"
    assert normalized.provenance.normalizer_version == "1.0.0"


def test_no_response_does_not_call_parser_and_preserves_capture_model() -> None:
    normalized = ProbeNormalizationService().normalize(
        evidence(None, outcome="TIMEOUT")
    )

    assert normalized.status is NormalizationStatus.NO_RESPONSE
    assert normalized.response is None
    assert normalized.target.reported_model == "capture-model"
    assert normalized.citations == []
    assert normalized.citation_supports == []
    assert normalized.search.observed is False
    assert normalized.provenance.normalizer == "gemini-generate-content"
    assert normalized.provenance.normalizer_version == "1.0.0"


def test_unsupported_provider_surface_is_not_sent_to_a_normalizer() -> None:
    normalized = ProbeNormalizationService().normalize(
        evidence(
            gemini_body(),
            provider="openai",
            surface="responses",
        )
    )

    assert normalized.status is NormalizationStatus.UNSUPPORTED
    assert normalized.response is None
    assert normalized.target.provider == "openai"
    assert normalized.target.surface == "responses"
    assert normalized.provenance.normalizer == "unsupported"
    assert normalized.provenance.normalizer_version == "0"


@pytest.mark.parametrize(
    ("body", "outcome"),
    [
        (b"not-json", "RESPONSE"),
        (b"{\"error\":{\"status\":\"INVALID_ARGUMENT\"}}", "HTTP_ERROR"),
        (b"{\"candidates\":[]}", "RESPONSE"),
    ],
)
def test_invalid_or_non_response_payload_is_parse_error(
    body: bytes,
    outcome: str,
) -> None:
    normalized = ProbeNormalizationService().normalize(
        evidence(body, outcome=outcome)
    )

    assert normalized.status is NormalizationStatus.PARSE_ERROR
    assert normalized.response is None
    assert normalized.provenance.response_artifact_id == ARTIFACT_ID


def test_blocked_prompt_is_valid_provider_response_without_text() -> None:
    body = json.dumps(
        {
            "modelVersion": "gemini-blocked-model",
            "candidates": [],
            "promptFeedback": {"blockReason": "SAFETY"},
        }
    ).encode()

    normalized = ProbeNormalizationService().normalize(evidence(body))

    assert normalized.status is NormalizationStatus.NORMALIZED
    assert normalized.response is None
    assert normalized.target.reported_model == "gemini-blocked-model"
    assert normalized.search.observed is False


def test_service_consumes_provider_neutral_result_without_provider_rules() -> None:
    registry = NormalizerRegistry(
        registrations=[("custom", "generate", ProviderNeutralNormalizer())]
    )
    body = json.dumps({"answer": "Custom response"}).encode()

    normalized = ProbeNormalizationService(registry).normalize(
        evidence(
            body,
            provider="custom",
            surface="generate",
        )
    )

    assert normalized.status is NormalizationStatus.NORMALIZED
    assert normalized.response is not None
    assert normalized.response.text == "Custom response"
    assert normalized.target.reported_model == "provider-reported-model"
    assert normalized.provenance.normalizer == "provider-neutral-test"


def test_registry_resolves_gemini_and_reports_missing_pair() -> None:
    registry = NormalizerRegistry()

    normalizer = registry.resolve("gemini", "generate-content")

    assert normalizer.NAME == "gemini-generate-content"
    assert normalizer.VERSION == "1.0.0"

    openai_normalizer = registry.resolve("openai", "responses-api")
    assert openai_normalizer.NAME == "openai-responses"
    assert openai_normalizer.VERSION == "1.0.0"

    with pytest.raises(NormalizerNotFoundError):
        registry.resolve("unknown", "surface")
