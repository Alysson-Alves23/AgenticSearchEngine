from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import ValidationError

from agent_visibility_analysis.metrics.calculator import (
    ConsolidatedMetricInput,
    MetricsCalculator,
)
from agent_visibility_analysis.metrics.model import (
    MetricScope,
    MetricSnapshot,
    canonical_document_sha256,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    ConsolidatedProbeAnalysis,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


class ConsolidatedAnalysisReader(Protocol):
    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None:
        """Load one exact consolidated source document."""


class MetricSnapshotWriter(Protocol):
    def save(self, snapshot: MetricSnapshot) -> UUID:
        """Persist one append-only metric snapshot."""


class MetricsServiceError(ValueError):
    """Base error for invalid metric scopes or source documents."""


class MetricSourceNotFound(MetricsServiceError):
    """A selected consolidated analysis ID does not exist."""


class MetricSourceInvalid(MetricsServiceError):
    """A selected consolidated source cannot be validated."""


class MetricsService:
    """Resolve an explicit scope, calculate metrics and optionally persist them."""

    def __init__(
        self,
        analysis_repository: ConsolidatedAnalysisReader,
        snapshot_repository: MetricSnapshotWriter | None = None,
        calculator: MetricsCalculator | None = None,
    ) -> None:
        self._analysis_repository = analysis_repository
        self._snapshot_repository = snapshot_repository
        self._calculator = calculator or MetricsCalculator()

    def calculate(self, scope: MetricScope) -> MetricSnapshot:
        return self._calculator.calculate(self.resolve_inputs(scope))

    def resolve_inputs(self, scope: MetricScope) -> list[ConsolidatedMetricInput]:
        inputs: list[ConsolidatedMetricInput] = []
        for analysis_id in scope.consolidated_analysis_ids:
            persisted = self._analysis_repository.find(analysis_id)
            if persisted is None:
                raise MetricSourceNotFound(
                    "Selected consolidated analysis does not exist: "
                    f"{analysis_id}"
                )
            if persisted.analysis_type != "consolidated_probe":
                raise MetricSourceInvalid(
                    "Selected metric source has analysis_type "
                    f"{persisted.analysis_type!r}, expected "
                    "'consolidated_probe'"
                )
            try:
                document = ConsolidatedProbeAnalysis.model_validate(
                    persisted.document
                )
            except ValidationError as exc:
                raise MetricSourceInvalid(
                    f"Selected consolidated analysis {analysis_id} is invalid"
                ) from exc
            if document.ANALYSIS_TYPE != persisted.analysis_type:
                raise MetricSourceInvalid(
                    "Selected consolidated document declares an incompatible "
                    "analysis type"
                )
            if persisted.id != analysis_id:
                raise MetricSourceInvalid(
                    "Analysis repository returned a different source ID"
                )
            if persisted.document_sha256 != canonical_document_sha256(document):
                raise MetricSourceInvalid(
                    "Selected consolidated document hash does not match storage"
                )
            inputs.append(
                ConsolidatedMetricInput(
                    reference=AnalysisComponentReference(
                        analysis_id=persisted.id,
                        analysis_type=persisted.analysis_type,
                        document_sha256=persisted.document_sha256,
                    ),
                    document=document,
                )
            )
        return inputs

    def calculate_and_persist(self, scope: MetricScope) -> UUID:
        if self._snapshot_repository is None:
            raise MetricsServiceError(
                "A snapshot repository is required for persistence"
            )
        snapshot = self.calculate(scope)
        return self._snapshot_repository.save(snapshot)


__all__ = [
    "ConsolidatedAnalysisReader",
    "MetricSnapshotWriter",
    "MetricSourceInvalid",
    "MetricSourceNotFound",
    "MetricsService",
    "MetricsServiceError",
]
