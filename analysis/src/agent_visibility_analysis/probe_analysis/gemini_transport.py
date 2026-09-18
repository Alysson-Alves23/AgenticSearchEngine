from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent_visibility_analysis.probe_analysis.structured_output import (
    StructuredGeneration,
)


class GeminiTransport(Protocol):
    """HTTP boundary shared by provider-specific Gemini judges."""

    def post(
        self,
        *,
        endpoint: str,
        headers: Mapping[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        """POST a JSON request and return the response body."""


class GeminiError(RuntimeError):
    """Base error for visible failures at the Gemini boundary."""


class GeminiProviderError(GeminiError):
    """The provider rejected the request or could not be reached."""


class GeminiTimeoutError(GeminiError):
    """The provider request exceeded the configured timeout."""


class GeminiStructuredOutputError(GeminiError):
    """The provider response was not the expected structured result."""


@dataclass(frozen=True)
class GeminiGenerationResult(StructuredGeneration):
    pass


class UrllibGeminiTransport:
    """Small stdlib HTTP transport for the Gemini Generate Content API."""

    def post(
        self,
        *,
        endpoint: str,
        headers: Mapping[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        request = Request(
            endpoint,
            data=body,
            headers=dict(headers),
            method="POST",
        )

        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return response.read()
        except HTTPError as exc:
            detail = self._http_error_detail(exc)
            suffix = f": {detail}" if detail else ""
            raise GeminiProviderError(
                f"Gemini HTTP error: status={exc.code}{suffix}"
            ) from exc
        except TimeoutError as exc:
            raise GeminiTimeoutError("Gemini request timed out") from exc
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise GeminiTimeoutError("Gemini request timed out") from exc
            raise GeminiProviderError("Gemini request failed") from exc
        except OSError as exc:
            raise GeminiProviderError("Gemini request failed") from exc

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
        error = payload.get("error")
        if not isinstance(error, dict):
            return ""

        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()[:500]
        return ""


class GeminiStructuredOutputClient:
    """Shared Generate Content client used by semantic judges."""

    DEFAULT_ENDPOINT = (
        "https://generativelanguage.googleapis.com/v1beta/models"
    )
    _MODEL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}\Z"
    )

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        endpoint: str = DEFAULT_ENDPOINT,
        timeout_seconds: float = 30.0,
        transport: GeminiTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("Gemini API key must not be empty")
        if not self._MODEL_PATTERN.fullmatch(model):
            raise ValueError(
                "Gemini model must be a non-empty model id without a slash"
            )
        if not endpoint.startswith(("https://", "http://")):
            raise ValueError("Gemini endpoint must use HTTP or HTTPS")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Gemini timeout_seconds must be greater than zero")

        self._api_key = api_key
        self.REQUESTED_MODEL = model
        self._endpoint = f"{endpoint.rstrip('/')}/{model}:generateContent"
        self._timeout_seconds = timeout_seconds
        self._transport = (
            transport if transport is not None else UrllibGeminiTransport()
        )

    def generate(
        self,
        *,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> GeminiGenerationResult:
        raw_body = self._transport.post(
            endpoint=self._endpoint,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,
            },
            body=self._request_body(prompt, response_schema),
            timeout_seconds=self._timeout_seconds,
        )
        payload = self._decode_provider_response(raw_body)
        return GeminiGenerationResult(
            text=self._extract_generated_text(payload),
            reported_model=self._reported_model(payload),
        )

    @classmethod
    def _request_body(
        cls,
        prompt: str,
        response_schema: dict[str, Any],
    ) -> bytes:
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "candidateCount": 1,
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _decode_provider_response(raw_body: bytes) -> dict[str, Any]:
        try:
            payload = json.loads(raw_body)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            raise GeminiStructuredOutputError(
                "Gemini response is not valid JSON"
            ) from exc

        if not isinstance(payload, dict):
            raise GeminiStructuredOutputError(
                "Gemini response must be a JSON object"
            )

        if "error" in payload:
            raise GeminiProviderError(
                "Gemini response contains a provider error"
            )

        return payload

    @staticmethod
    def _reported_model(payload: Mapping[str, Any]) -> str | None:
        for key in ("modelVersion", "model"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
        return None

    @staticmethod
    def _extract_generated_text(payload: Mapping[str, Any]) -> str:
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or len(candidates) != 1:
            raise GeminiStructuredOutputError(
                "Gemini response must contain exactly one candidate"
            )

        candidate = candidates[0]
        if not isinstance(candidate, dict):
            raise GeminiStructuredOutputError(
                "Gemini candidate must be an object"
            )

        content = candidate.get("content")
        if not isinstance(content, dict):
            raise GeminiStructuredOutputError(
                "Gemini candidate has no content"
            )

        parts = content.get("parts")
        if not isinstance(parts, list):
            raise GeminiStructuredOutputError("Gemini content has no parts")

        texts = [
            part["text"]
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        if len(texts) != 1:
            raise GeminiStructuredOutputError(
                "Gemini response must contain exactly one text part"
            )
        return texts[0]
