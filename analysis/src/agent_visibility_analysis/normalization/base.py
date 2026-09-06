from __future__ import annotations

from typing import Any, Protocol


class ProbeNormalizer(Protocol):
    NAME: str
    VERSION: str

    def normalize_response(self, payload: dict[str, Any]) -> tuple[Any, ...]:
        """Normalize a provider response payload in memory."""
