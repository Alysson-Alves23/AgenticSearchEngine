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
    EntityPerception,
    JudgeEntity,
    JudgeExecutionMetadata,
    PerceptionEvidence,
    PerceptionJudgeRawEntity,
    PerceptionJudgeResult,
    PerceptionJudgeStructuredOutput,
    PerceptionPolarity,
)
from agent_visibility_analysis.probe_analysis.structured_output import (
    StructuredOutputClient,
)

PerceptionJudgeTransport = GeminiTransport
UrllibPerceptionJudgeTransport = UrllibGeminiTransport
GeminiPerceptionJudgeError = GeminiError
GeminiPerceptionJudgeProviderError = GeminiProviderError
GeminiPerceptionJudgeTimeoutError = GeminiTimeoutError
GeminiPerceptionJudgeStructuredOutputError = GeminiStructuredOutputError


class GeminiPerceptionJudgeEvidenceError(GeminiPerceptionJudgeError):
    """The model returned evidence that cannot be anchored literally."""


class GeminiPerceptionJudge:
    """Gemini-backed implementation of the provider-neutral perception judge."""

    NAME = "perception-judge"
    VERSION = "1.0.0"
    PROVIDER = "gemini"
    PROMPT_VERSION = "gemini-perception-judge-prompt-1.0.0"

    RESPONSE_SCHEMA: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "entities": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "entity_id": {"type": "string"},
                        "perceptions": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "polarity": {
                                        "type": "string",
                                        "enum": [
                                            "POSITIVE",
                                            "NEGATIVE",
                                            "MIXED",
                                            "NEUTRAL",
                                        ],
                                    },
                                    "evidence_text": {"type": "string"},
                                },
                                "required": [
                                    "polarity",
                                    "evidence_text",
                                ],
                            },
                        },
                    },
                    "required": ["entity_id", "perceptions"],
                },
            }
        },
        "required": ["entities"],
    }

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        endpoint: str = GeminiStructuredOutputClient.DEFAULT_ENDPOINT,
        timeout_seconds: float = 30.0,
        transport: PerceptionJudgeTransport | None = None,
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
    ) -> PerceptionJudgeResult:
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
        localized_entities = self._localize_evidence(structured, response_text)
        return PerceptionJudgeResult(
            entities=localized_entities,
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

        return f"""You are a strict, multilingual semantic perception extractor.
Extract only evaluative or descriptive characterizations directly associated with
each supplied entity in the observable response text. Use the original query as
context, but use no external knowledge.

Return exactly one object for every supplied entity, with no duplicate entity ids.
An entity may legitimately have zero perceptions. Multiple perceptions are allowed.
Each perception polarity must be POSITIVE, NEGATIVE, MIXED, or NEUTRAL.
Return evidence_text as a non-empty, literal substring copied from response_text.
Do not return character indexes; the application will locate the substring.

Preserve the literal wording. Do not create categories, canonical labels, scores,
clusters, summaries, generalized concepts, or normalized synonyms. Do not invent
entities or perceptions. Do not use knowledge outside query and response_text.
Mere mention, citation, position in a list, or the statement that an entity was
chosen/recommended is not a perception by itself. Do not convert recommendation
evidence into a perception. Extract the actual words that characterize the entity.

The language field identifies the language to interpret. Evidence must remain
exactly as written in response_text, including accents, case, and punctuation.

Input JSON:
{serialized_input}
"""

    @staticmethod
    def _parse_structured_output(
        generated_text: str,
    ) -> PerceptionJudgeStructuredOutput:
        try:
            raw_output = json.loads(generated_text)
            return PerceptionJudgeStructuredOutput.model_validate(raw_output)
        except (
            json.JSONDecodeError,
            TypeError,
            ValidationError,
        ) as exc:
            raise GeminiPerceptionJudgeStructuredOutputError(
                "Gemini structured output does not match the perception contract"
            ) from exc

    @staticmethod
    def _localize_evidence(
        structured: PerceptionJudgeStructuredOutput,
        response_text: str,
    ) -> list[EntityPerception]:
        result: list[EntityPerception] = []
        for raw_entity in structured.entities:
            perceptions = [
                GeminiPerceptionJudge._localize_perception(
                    raw_entity,
                    raw_evidence.evidence_text,
                    raw_evidence.polarity,
                    response_text,
                )
                for raw_evidence in raw_entity.perceptions
            ]
            result.append(
                EntityPerception(
                    entity_id=raw_entity.entity_id,
                    perceptions=perceptions,
                )
            )
        return result

    @staticmethod
    def _localize_perception(
        raw_entity: PerceptionJudgeRawEntity,
        evidence_text: str,
        polarity: PerceptionPolarity,
        response_text: str,
    ) -> PerceptionEvidence:
        try:
            start, end = locate_unique_model_evidence(response_text, evidence_text)
        except LiteralEvidenceError as exc:
            raise GeminiPerceptionJudgeEvidenceError(
                f"Evidence for {raw_entity.entity_id}: {exc}"
            ) from exc

        return PerceptionEvidence(
            start=start,
            end=end,
            text=response_text[start:end],
            polarity=polarity,
        )
