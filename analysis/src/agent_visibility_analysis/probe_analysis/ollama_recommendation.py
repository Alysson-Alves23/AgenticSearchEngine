from __future__ import annotations

from agent_visibility_analysis.probe_analysis.gemini_recommendation import (
    GeminiRecommendationJudge,
    GeminiRecommendationJudgeEvidenceError,
)
from agent_visibility_analysis.probe_analysis.ollama_transport import (
    OllamaError,
    OllamaProviderError,
    OllamaStructuredOutputClient,
    OllamaStructuredOutputError,
    OllamaTimeoutError,
    OllamaTransport,
)
from agent_visibility_analysis.probe_analysis.structured_output import (
    StructuredOutputClient,
)


class OllamaRecommendationJudge(GeminiRecommendationJudge):
    """Ollama-backed recommendation judge using the shared domain contract."""

    PROVIDER = "ollama"
    PROMPT_VERSION = "ollama-recommendation-judge-prompt-1.0.0"

    def __init__(
        self,
        *,
        model: str,
        endpoint: str = OllamaStructuredOutputClient.DEFAULT_ENDPOINT,
        timeout_seconds: float = 180.0,
        transport: OllamaTransport | None = None,
    ) -> None:
        self._client: StructuredOutputClient = OllamaStructuredOutputClient(
            model=model,
            endpoint=endpoint,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self.REQUESTED_MODEL = self._client.REQUESTED_MODEL


OllamaRecommendationJudgeError = OllamaError
OllamaRecommendationJudgeEvidenceError = GeminiRecommendationJudgeEvidenceError
OllamaRecommendationJudgeProviderError = OllamaProviderError
OllamaRecommendationJudgeTimeoutError = OllamaTimeoutError
OllamaRecommendationJudgeStructuredOutputError = OllamaStructuredOutputError

__all__ = [
    "OllamaRecommendationJudge",
    "OllamaRecommendationJudgeError",
    "OllamaRecommendationJudgeEvidenceError",
    "OllamaRecommendationJudgeProviderError",
    "OllamaRecommendationJudgeStructuredOutputError",
    "OllamaRecommendationJudgeTimeoutError",
]
