from __future__ import annotations

import json
from typing import Any, ClassVar

from pydantic import ValidationError

from agent_visibility_analysis.probe_analysis.gemini_transport import (
    GeminiError,
    GeminiProviderError,
    GeminiStructuredOutputClient,
    GeminiStructuredOutputError,
    GeminiTimeoutError,
    GeminiTransport,
    UrllibGeminiTransport,
)
from agent_visibility_analysis.probe_analysis.literal_evidence import (
    LiteralEvidenceError,
    locate_unique_model_evidence,
)
from agent_visibility_analysis.probe_analysis.model import (
    JudgeEntity,
    JudgeExecutionMetadata,
    RecommendationEvidence,
    RecommendationJudgeDecision,
    RecommendationJudgeResult,
    RecommendationJudgeStructuredOutput,
)
from agent_visibility_analysis.probe_analysis.structured_output import (
    StructuredOutputClient,
)

RecommendationJudgeTransport = GeminiTransport
UrllibRecommendationJudgeTransport = UrllibGeminiTransport
GeminiRecommendationJudgeError = GeminiError
GeminiRecommendationJudgeProviderError = GeminiProviderError
GeminiRecommendationJudgeTimeoutError = GeminiTimeoutError
GeminiRecommendationJudgeStructuredOutputError = GeminiStructuredOutputError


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
        self._client: StructuredOutputClient = GeminiStructuredOutputClient(
            api_key=api_key,
            model=model,
            endpoint=endpoint,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self.REQUESTED_MODEL = self._client.REQUESTED_MODEL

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
        generation = self._client.generate(
            prompt=prompt,
            response_schema=self.RESPONSE_SCHEMA,
        )
        structured = self._parse_structured_output(generation.text)
        decisions = self._localize_evidence(structured, response_text)
        return RecommendationJudgeResult(
            decisions=decisions,
            execution=JudgeExecutionMetadata(
                provider=self.PROVIDER,
                requested_model=self.REQUESTED_MODEL,
                reported_model=generation.reported_model,
                prompt_version=self.PROMPT_VERSION,
            ),
        )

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
    ) -> list[RecommendationJudgeDecision]:
        decisions: list[RecommendationJudgeDecision] = []
        for raw_decision in structured.decisions:
            evidence_text = raw_decision.evidence_text
            if not evidence_text.strip():
                raise GeminiRecommendationJudgeEvidenceError(
                    f"Evidence for {raw_decision.entity_id} is empty"
                )

            try:
                start, end = locate_unique_model_evidence(
                    response_text,
                    evidence_text,
                )
            except LiteralEvidenceError as exc:
                raise GeminiRecommendationJudgeEvidenceError(
                    f"Evidence for {raw_decision.entity_id}: {exc}"
                ) from exc

            decisions.append(
                RecommendationJudgeDecision(
                    entity_id=raw_decision.entity_id,
                    decision=raw_decision.decision,
                    strength=raw_decision.strength,
                    evidence=[
                        RecommendationEvidence(
                            start=start,
                            end=end,
                            text=response_text[start:end],
                        )
                    ],
                )
            )

        return decisions
