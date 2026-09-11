from __future__ import annotations

from collections.abc import Iterable

from agent_visibility_analysis.normalization.base import ProbeNormalizer
from agent_visibility_analysis.normalization.gemini.generate_content import (
    GeminiGenerateContentNormalizer,
)
from agent_visibility_analysis.normalization.openai.responses import (
    OpenAiResponsesNormalizer,
)


class NormalizerNotFoundError(LookupError):
    """Raised when no normalizer supports a provider/surface pair."""


class NormalizerRegistry:
    def __init__(
        self,
        registrations: Iterable[tuple[str, str, ProbeNormalizer]] | None = None,
    ) -> None:
        self._normalizers: dict[tuple[str, str], ProbeNormalizer] = {}

        if registrations is None:
            registrations = (
                (
                    "gemini",
                    "generate-content",
                    GeminiGenerateContentNormalizer(),
                ),
                (
                    "openai",
                    "responses-api",
                    OpenAiResponsesNormalizer(),
                ),
            )

        for provider, surface, normalizer in registrations:
            self.register(provider, surface, normalizer)

    def register(
        self,
        provider: str,
        surface: str,
        normalizer: ProbeNormalizer,
    ) -> None:
        self._normalizers[(provider, surface)] = normalizer

    def resolve(self, provider: str, surface: str) -> ProbeNormalizer:
        try:
            return self._normalizers[(provider, surface)]
        except KeyError as error:
            raise NormalizerNotFoundError(
                f"No normalizer registered for {provider}/{surface}"
            ) from error

    def registrations(self) -> tuple[tuple[str, str, str, str], ...]:
        """Return stable provider/surface/normalizer/version registrations."""
        return tuple(
            sorted(
                (
                    provider,
                    surface,
                    normalizer.NAME,
                    normalizer.VERSION,
                )
                for (provider, surface), normalizer in self._normalizers.items()
            )
        )
