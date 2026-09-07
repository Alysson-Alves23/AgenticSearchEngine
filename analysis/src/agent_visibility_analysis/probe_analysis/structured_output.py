from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class StructuredGeneration:
    text: str
    reported_model: str | None


class StructuredOutputClient(Protocol):
    REQUESTED_MODEL: str

    def generate(
        self,
        *,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> StructuredGeneration:
        """Generate a provider response constrained by a JSON schema."""


__all__ = ["StructuredGeneration", "StructuredOutputClient"]
