from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import Any, ClassVar, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import ValidationError

from agent_visibility_analysis.probe_analysis.model import (
    JudgeEntity,
    RecommendationEvidence,
    RecommendationJudgeDecision,
    RecommendationJudgeResult,
    RecommendationJudgeStructuredOutput,
)


class RecommendationJudgeTransport(Protocol):
    """HTTP boundary used by the Gemini judge and its contract tests."""

    def post(
        self,
        *,
        endpoint: str,
        headers: Mapping[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        """POST a JSON request and return the response body."""


class UrllibRecommendationJudgeTransport:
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
            raise GeminiRecommendationJudgeProviderError(
                f"Gemini HTTP error: status={exc.code}{suffix}"
            ) from exc
        except TimeoutError as exc:
            raise GeminiRecommendationJudgeTimeoutError(
                "Gemini request timed out"
            ) from exc
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise GeminiRecommendationJudgeTimeoutError(
                    "Gemini request timed out"
                ) from exc
            raise GeminiRecommendationJudgeProviderError(
                "Gemini request failed"
            ) from exc
        except OSError as exc:
            raise GeminiRecommendationJudgeProviderError(
                "Gemini request failed"
            ) from exc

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


class GeminiRecommendationJudgeError(RuntimeError):
    """Base error for visible failures at the Gemini judge boundary."""


class GeminiRecommendationJudgeProviderError(GeminiRecommendationJudgeError):
    """The provider rejected the request or could not be reached."""


class GeminiRecommendationJudgeTimeoutError(GeminiRecommendationJudgeError):
    """The provider request exceeded the configured timeout."""


class GeminiRecommendationJudgeStructuredOutputError(
    GeminiRecommendationJudgeError
):
    """The provider response was not the expected structured result."""


class GeminiRecommendationJudgeEvidenceError(GeminiRecommendationJudgeError):
    """The model returned evidence that cannot be anchored literally."""


class GeminiRecommendationJudge:
    """Gemini-backed implementation of the provider-neutral judge contract."""

    NAME = "recommendation-judge"
    VERSION = "1.0.0"
    PROVIDER = "gemini"
    PROMPT_VERSION = "gemini-recommendation-judge-prompt-1.0.0"

    RESPONSE_SCHEMA: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "decisions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "entity_id": {"type": "string"},
                        "decision": {
                            "type": "string",
                            "enum": [
                                "RECOMMENDED",
                                "DISCOURAGED",
                                "NEUTRAL",
                                "UNCERTAIN",
                            ],
                        },
                        "strength": {
                            "type": "string",
                            "enum": ["PRIMARY", "ALTERNATIVE", "NONE"],
                        },
                        "evidence_text": {"type": "string"},
                    },
                    "required": [
                        "entity_id",
                        "decision",
                        "strength",
                        "evidence_text",
                    ],
                },
            }
        },
        "required": ["decisions"],
    }

    _MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}\Z")

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        endpoint: str = (
            "https://generativelanguage.googleapis.com/v1beta/models"
        ),
        timeout_seconds: float = 30.0,
        transport: RecommendationJudgeTransport | None = None,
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
        self.REPORTED_MODEL: str | None = None
        self._endpoint = f"{endpoint.rstrip('/')}/{model}:generateContent"
        self._timeout_seconds = timeout_seconds
        self._transport = (
            transport
            if transport is not None
            else UrllibRecommendationJudgeTransport()
        )

    def judge(
        self,
        *,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> RecommendationJudgeResult:
        prompt = self._build_prompt(
            query=query,
            response_text=response_text,
            language=language,
            entities=entities,
        )
        request_body = self._request_body(prompt)
        raw_body = self._transport.post(
            endpoint=self._endpoint,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,
            },
            body=request_body,
            timeout_seconds=self._timeout_seconds,
        )

        payload = self._decode_provider_response(raw_body)
        self.REPORTED_MODEL = self._reported_model(payload)
        generated_text = self._extract_generated_text(payload)
        structured = self._parse_structured_output(generated_text)
        return self._localize_evidence(structured, response_text)

    @classmethod
    def _build_prompt(
        cls,
        *,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> str:
        input_document = {
            "query": query,
            "response_text": response_text,
            "language": language,
            "entities": [
                {
                    "entity_id": str(entity.entity_id),
                    "canonical_name": entity.canonical_name,
                    "mentions": [
                        mention.model_dump(mode="json")
                        for mention in entity.mentions
                    ],
                }
                for entity in entities
            ],
        }
        serialized_input = json.dumps(
            input_document,
            ensure_ascii=False,
            sort_keys=True,
        )

        return f"""You are a strict, multilingual semantic classification judge.
Classify only the recommendation content observable in the supplied response.
Use the original query as semantic context, but use no external knowledge.
Do not explain the original agent's reasoning and do not invent entities.

Return exactly one decision for every supplied entity, with no duplicates.
The decision must be one of RECOMMENDED, DISCOURAGED, NEUTRAL, or UNCERTAIN.
The strength must be one of PRIMARY, ALTERNATIVE, or NONE.
PRIMARY means an observable main choice or preference.
ALTERNATIVE means an option explicitly recommended without being the main choice.
DISCOURAGED requires an observable orientation against the entity.
UNCERTAIN means the text does not support a safe classification.
For NEUTRAL, DISCOURAGED, and UNCERTAIN, strength must be NONE.
For RECOMMENDED, strength must be PRIMARY or ALTERNATIVE.

Mere mention, feature description, popularity, factual description, or comparison
alone is not a recommendation. Do not infer recommendation from position, praise,
citations, or outside knowledge.

Return evidence_text as a non-empty, literal substring copied from response_text.
Do not return character indexes. The application will locate the substring.
The language field identifies the response language; interpret the response in
that language while preserving evidence_text exactly as written.

Input JSON:
{serialized_input}
"""

    @classmethod
    def _request_body(cls, prompt: str) -> bytes:
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "candidateCount": 1,
                "responseMimeType": "application/json",
                "responseSchema": cls.RESPONSE_SCHEMA,
            },
        }
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _decode_provider_response(raw_body: bytes) -> dict[str, Any]:
        try:
            payload = json.loads(raw_body)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini response is not valid JSON"
            ) from exc

        if not isinstance(payload, dict):
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini response must be a JSON object"
            )

        if "error" in payload:
            raise GeminiRecommendationJudgeProviderError(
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
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini response must contain exactly one candidate"
            )

        candidate = candidates[0]
        if not isinstance(candidate, dict):
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini candidate must be an object"
            )

        content = candidate.get("content")
        if not isinstance(content, dict):
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini candidate has no content"
            )

        parts = content.get("parts")
        if not isinstance(parts, list):
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini content has no parts"
            )

        texts = [
            part["text"]
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        if len(texts) != 1:
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini response must contain exactly one text part"
            )
        return texts[0]

    @staticmethod
    def _parse_structured_output(
        generated_text: str,
    ) -> RecommendationJudgeStructuredOutput:
        try:
            raw_output = json.loads(generated_text)
            return RecommendationJudgeStructuredOutput.model_validate(raw_output)
        except (
            json.JSONDecodeError,
            TypeError,
            ValidationError,
        ) as exc:
            raise GeminiRecommendationJudgeStructuredOutputError(
                "Gemini structured output does not match the judge contract"
            ) from exc

    @staticmethod
    def _localize_evidence(
        structured: RecommendationJudgeStructuredOutput,
        response_text: str,
    ) -> RecommendationJudgeResult:
        decisions: list[RecommendationJudgeDecision] = []
        for raw_decision in structured.decisions:
            evidence_text = raw_decision.evidence_text
            if not evidence_text.strip():
                raise GeminiRecommendationJudgeEvidenceError(
                    f"Evidence for {raw_decision.entity_id} is empty"
                )

            start = response_text.find(evidence_text)
            if start < 0:
                raise GeminiRecommendationJudgeEvidenceError(
                    f"Evidence for {raw_decision.entity_id} is not literal response text"
                )

            if response_text.find(evidence_text, start + 1) >= 0:
                raise GeminiRecommendationJudgeEvidenceError(
                    f"Evidence for {raw_decision.entity_id} is ambiguous"
                )

            end = start + len(evidence_text)
            decisions.append(
                RecommendationJudgeDecision(
                    entity_id=raw_decision.entity_id,
                    decision=raw_decision.decision,
                    strength=raw_decision.strength,
                    evidence=[
                        RecommendationEvidence(
                            start=start,
                            end=end,
                            text=evidence_text,
                        )
                    ],
                )
            )

        return RecommendationJudgeResult(decisions=decisions)
