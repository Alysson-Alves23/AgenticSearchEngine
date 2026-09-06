from __future__ import annotations

from typing import Any, Protocol

from agent_visibility_analysis.normalization.model import (
    ProviderNormalizationResult,
)


class ProbeNormalizer(Protocol):
    NAME: str
    VERSION: str

    def normalize_response(
        self,
        payload: dict[str, Any],
    ) -> ProviderNormalizationResult:
        """Normalize a provider response payload in memory."""
