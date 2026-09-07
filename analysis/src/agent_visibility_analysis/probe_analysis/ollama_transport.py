from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent_visibility_analysis.probe_analysis.structured_output import (
    StructuredGeneration,
)


class OllamaTransport(Protocol):
    def post(
        self,
        *,
        endpoint: str,
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        """POST a request to the local Ollama HTTP API."""


class OllamaError(RuntimeError):
    """Base error for failures at the local model boundary."""


class OllamaProviderError(OllamaError):
    """Ollama rejected the request or could not be reached."""


class OllamaTimeoutError(OllamaError):
    """The local model exceeded the configured timeout."""


class OllamaStructuredOutputError(OllamaError):
    """Ollama did not return the expected structured output envelope."""


@dataclass(frozen=True)
class OllamaGenerationResult(StructuredGeneration):
    pass


class UrllibOllamaTransport:
    """Small stdlib transport for the local Ollama API."""

    def post(
        self,
        *,
        endpoint: str,
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        request = Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return response.read()
        except HTTPError as exc:
            detail = self._http_error_detail(exc)
            suffix = f": {detail}" if detail else ""
            raise OllamaProviderError(
                f"Ollama HTTP error: status={exc.code}{suffix}"
            ) from exc
        except TimeoutError as exc:
            raise OllamaTimeoutError("Ollama request timed out") from exc
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise OllamaTimeoutError("Ollama request timed out") from exc
            raise OllamaProviderError("Ollama request failed") from exc
        except OSError as exc:
            raise OllamaProviderError("Ollama request failed") from exc

    @staticmethod
    def _http_error_detail(exc: HTTPError) -> str:
        try:
            body = exc.read()
        except OSError:
            return ""

        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
            return ""

        if not isinstance(payload, dict):
            return ""
        message = payload.get("error")
        if isinstance(message, str) and message.strip():
            return message.strip()[:500]
        return ""


class OllamaStructuredOutputClient:
    """Generate JSON-constrained output from a local Ollama model."""

    DEFAULT_ENDPOINT = "http://127.0.0.1:11434"

    def __init__(
        self,
        *,
        model: str,
        endpoint: str = DEFAULT_ENDPOINT,
        timeout_seconds: float = 180.0,
        transport: OllamaTransport | None = None,
    ) -> None:
        if not model.strip():
            raise ValueError("Ollama model must not be empty")
        if not endpoint.startswith(("http://", "https://")):
            raise ValueError("Ollama endpoint must use HTTP or HTTPS")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Ollama timeout_seconds must be greater than zero")

        self.REQUESTED_MODEL = model
        self._endpoint = f"{endpoint.rstrip('/')}/api/generate"
        self._timeout_seconds = timeout_seconds
        self._transport = transport or UrllibOllamaTransport()

    def generate(
        self,
        *,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> OllamaGenerationResult:
        raw_body = self._transport.post(
            endpoint=self._endpoint,
            body=self._request_body(
                model=self.REQUESTED_MODEL,
                prompt=prompt,
                response_schema=response_schema,
            ),
            timeout_seconds=self._timeout_seconds,
        )
        payload = self._decode_provider_response(raw_body)
        text = payload.get("response")
        if not isinstance(text, str):
            raise OllamaStructuredOutputError(
                "Ollama response has no string response field"
            )
        reported_model = payload.get("model")
        return OllamaGenerationResult(
            text=text,
            reported_model=(
                reported_model if isinstance(reported_model, str) else None
            ),
        )

    @staticmethod
    def _request_body(
        *,
        model: str,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> bytes:
        body = {
            "model": model,
            "prompt": prompt,
            "format": response_schema,
            "stream": False,
            "options": {"temperature": 0},
        }
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _decode_provider_response(raw_body: bytes) -> Mapping[str, Any]:
        try:
            payload = json.loads(raw_body)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            raise OllamaStructuredOutputError(
                "Ollama response is not valid JSON"
            ) from exc

        if not isinstance(payload, dict):
            raise OllamaStructuredOutputError(
                "Ollama response must be a JSON object"
            )
        if "error" in payload:
            raise OllamaProviderError("Ollama response contains a provider error")
        return payload
