import json
from uuid import UUID

from agent_visibility_analysis.normalization.model import (
    NormalizedProbe,
    ProbeEvidence,
)
from agent_visibility_analysis.normalization.registry import NormalizerRegistry
from agent_visibility_analysis.normalization.service import ProbeNormalizationService
from agent_visibility_analysis.normalization.use_case import (
    ProbeNormalizationUseCase,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")


class InMemoryEvidenceRepository:
    def __init__(self, evidence: ProbeEvidence) -> None:
        self.evidence = evidence
        self.requested_run_id: UUID | None = None

    def get(self, run_id: UUID) -> ProbeEvidence:
        self.requested_run_id = run_id
        return self.evidence


class InMemoryNormalizationRepository:
    def __init__(self) -> None:
        self.saved: list[NormalizedProbe] = []

    def save(self, normalized: NormalizedProbe) -> UUID:
        self.saved.append(normalized)
        return UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


class RegistryOnlyNormalizer:
    NAME = "registry-only"
    VERSION = "2.0.0"

    def normalize_response(self, payload):
        raise AssertionError("normalizer should not be called by this test")


def test_normalize_run_composes_read_service_and_write_ports() -> None:
    evidence = ProbeEvidence(
        run_id=RUN_ID,
        provider="gemini",
        surface="generate-content",
        requested_model="gemini-3-flash-preview",
        reported_model=None,
        response_artifact_id=None,
        response_sha256=None,
        response_body=json.dumps(
            {
                "modelVersion": "gemini-reported",
                "candidates": [
                    {"content": {"parts": [{"text": "Resposta"}]}}
                ],
            }
        ).encode(),
        outcome="RESPONSE",
    )
    reader = InMemoryEvidenceRepository(evidence)
    writer = InMemoryNormalizationRepository()

    result = ProbeNormalizationUseCase(reader, writer).normalize_run(RUN_ID)

    assert reader.requested_run_id == RUN_ID
    assert result.run_id == RUN_ID
    assert result.response is not None
    assert result.response.text == "Resposta"
    assert len(writer.saved) == 1
    assert writer.saved[0] == result


def test_use_case_exposes_the_service_registry_to_the_processor() -> None:
    registry = NormalizerRegistry(
        registrations=[("custom", "surface", RegistryOnlyNormalizer())]
    )
    service = ProbeNormalizationService(registry)
    use_case = ProbeNormalizationUseCase(
        InMemoryEvidenceRepository(
            ProbeEvidence(
                run_id=RUN_ID,
                provider="custom",
                surface="surface",
                requested_model="custom-model",
                reported_model=None,
                response_artifact_id=None,
                response_sha256=None,
                response_body=None,
                outcome="TIMEOUT",
            )
        ),
        InMemoryNormalizationRepository(),
        service,
    )

    assert use_case.registrations() == (
        ("custom", "surface", "registry-only", "2.0.0"),
    )
