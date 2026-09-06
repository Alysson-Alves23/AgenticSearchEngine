from __future__ import annotations

from typing import Protocol
from uuid import UUID

from agent_visibility_analysis.normalization.model import (
    NormalizedProbe,
    ProbeEvidence,
)
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)


class EvidenceReader(Protocol):
    def get(self, run_id: UUID) -> ProbeEvidence:
        ...


class NormalizationWriter(Protocol):
    def save(self, normalized: NormalizedProbe) -> UUID:
        ...


class ProbeNormalizationUseCase:
    def __init__(
        self,
        evidence_repository: EvidenceReader,
        normalization_repository: NormalizationWriter,
        service: ProbeNormalizationService | None = None,
    ) -> None:
        self._evidence_repository = evidence_repository
        self._normalization_repository = normalization_repository
        self._service = service or ProbeNormalizationService()

    def normalize_run(self, run_id: UUID) -> NormalizedProbe:
        evidence = self._evidence_repository.get(run_id)
        normalized = self._service.normalize(evidence)
        self._normalization_repository.save(normalized)
        return normalized
