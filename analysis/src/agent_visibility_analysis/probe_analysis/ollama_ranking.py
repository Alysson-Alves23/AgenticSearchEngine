from __future__ import annotations

from agent_visibility_analysis.probe_analysis.gemini_ranking import (
    GeminiRankingJudge,
    GeminiRankingJudgeEvidenceError,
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


class OllamaRankingJudge(GeminiRankingJudge):
    """Ollama-backed ranking judge using the shared domain contract."""

    PROVIDER = "ollama"
    PROMPT_VERSION = "ollama-ranking-judge-prompt-1.0.0"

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


OllamaRankingJudgeError = OllamaError
OllamaRankingJudgeEvidenceError = GeminiRankingJudgeEvidenceError
OllamaRankingJudgeProviderError = OllamaProviderError
OllamaRankingJudgeTimeoutError = OllamaTimeoutError
OllamaRankingJudgeStructuredOutputError = OllamaStructuredOutputError

__all__ = [
    "OllamaRankingJudge",
    "OllamaRankingJudgeError",
    "OllamaRankingJudgeEvidenceError",
    "OllamaRankingJudgeProviderError",
    "OllamaRankingJudgeStructuredOutputError",
    "OllamaRankingJudgeTimeoutError",
]
