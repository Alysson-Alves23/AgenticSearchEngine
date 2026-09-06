from __future__ import annotations

from typing import Protocol
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    ProbeAnalysis,
)


class ProbeAnalyzer(Protocol):
    NAME: str
    VERSION: str

    def analyze(
        self,
        normalized: NormalizedProbe,
        context: AnalysisContext,
        *,
        normalization_id: UUID | None = None,
    ) -> ProbeAnalysis:
        """Produce a deterministic semantic observation for one probe."""

