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
    RankingEvidence,
    RankingJudgeDecision,
    RankingJudgeRawDecision,
    RankingJudgeRawRelation,
    RankingJudgeResult,
    RankingJudgeStructuredOutput,
    RankingRelation,
)
from agent_visibility_analysis.probe_analysis.structured_output import (
    StructuredOutputClient,
)

RankingJudgeTransport = GeminiTransport
UrllibRankingJudgeTransport = UrllibGeminiTransport
GeminiRankingJudgeError = GeminiError
GeminiRankingJudgeProviderError = GeminiProviderError
GeminiRankingJudgeTimeoutError = GeminiTimeoutError
GeminiRankingJudgeStructuredOutputError = GeminiStructuredOutputError


class GeminiRankingJudgeEvidenceError(GeminiRankingJudgeError):
    """The model returned evidence that cannot be anchored literally."""


class GeminiRankingJudge:
    """Gemini-backed implementation of the provider-neutral ranking judge."""

    NAME = "ranking-judge"
    VERSION = "1.0.0"
    PROVIDER = "gemini"
    PROMPT_VERSION = "gemini-ranking-judge-prompt-1.0.0"

    RESPONSE_SCHEMA: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "decisions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "entity_id": {"type": "string"},
                        "position": {
                            "type": "integer",
                            "minimum": 1,
                            "nullable": True,
                        },
                        "evidence_text": {"type": "string"},
                    },
                    "required": ["entity_id", "position", "evidence_text"],
                },
            },
            "relations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "ahead_entity_id": {"type": "string"},
                        "behind_entity_id": {"type": "string"},
                        "evidence_text": {"type": "string"},
                    },
                    "required": [
                        "ahead_entity_id",
                        "behind_entity_id",
                        "evidence_text",
                    ],
                },
            },
        },
        "required": ["decisions", "relations"],
    }

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        endpoint: str = GeminiStructuredOutputClient.DEFAULT_ENDPOINT,
        timeout_seconds: float = 30.0,
        transport: RankingJudgeTransport | None = None,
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
    ) -> RankingJudgeResult:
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
        decisions, relations = self._localize_evidence(
            structured,
            response_text,
        )
        return RankingJudgeResult(
            decisions=decisions,
            relations=relations,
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

        return f"""You are a strict, multilingual semantic ranking extractor.
Classify only explicit, observable absolute positions or relative ordering in the
provided response, using the original query as context. Use no external knowledge.

Return exactly one decision for every supplied entity, with no duplicate entity ids.
The decisions list must contain all supplied entities. Use an integer position only
for an explicit absolute rank or an explicitly stated main/first choice. Use null
when the response does not establish an absolute position, and use an empty
evidence_text in that case. A partial ranking is valid: a relative relation may be
returned without assigning global positions to either entity.

Return relations only when the response explicitly or unambiguously establishes
that one supplied entity is ahead of another. In a relation, ahead_entity_id is
preferred over behind_entity_id. A relative relation does not imply a global rank.
Do not invent entities, positions, relations, or evidence.

Do not infer ranking from recommendation strength, first textual mention, list order
unless the list is explicitly numbered/ranked, praise, popularity, product details,
perceptions, or citations. A statement that an entity is recommended is not by
itself a ranking. PRIMARY/ALTERNATIVE concepts from another analyzer are not ranks.
"Minha primeira escolha seria X" and "Minha principal escolha é X" may support
position 1 because they state an unambiguous main preference. "First choice",
"top choice", and equivalent wording in the response may have the same meaning.
"1. X\\n2. Y" may support positions 1 and 2. "X fica à frente de Y" may support
a relation without support for an absolute position.

Every non-null position and every relation must include evidence_text as a non-empty
literal substring copied exactly from response_text. Do not return character indexes;
the application computes spans deterministically. Preserve accents, case,
whitespace, and punctuation. If an absolute position or relation is not safely
supported by the text, leave the position null or omit the relation.

Input JSON:
{serialized_input}
"""

    @staticmethod
    def _parse_structured_output(
        generated_text: str,
    ) -> RankingJudgeStructuredOutput:
        try:
            raw_output = json.loads(generated_text)
            return RankingJudgeStructuredOutput.model_validate(raw_output)
        except (
            json.JSONDecodeError,
            TypeError,
            ValidationError,
        ) as exc:
            raise GeminiRankingJudgeStructuredOutputError(
                "Gemini structured output does not match the ranking contract"
            ) from exc

    @staticmethod
    def _localize_evidence(
        structured: RankingJudgeStructuredOutput,
        response_text: str,
    ) -> tuple[list[RankingJudgeDecision], list[RankingRelation]]:
        decisions = [
            GeminiRankingJudge._localize_decision(raw_decision, response_text)
            for raw_decision in structured.decisions
        ]
        relations = [
            GeminiRankingJudge._localize_relation(raw_relation, response_text)
            for raw_relation in structured.relations
        ]
        return decisions, relations

    @staticmethod
    def _localize_decision(
        raw_decision: RankingJudgeRawDecision,
        response_text: str,
    ) -> RankingJudgeDecision:
        if raw_decision.position is None:
            if raw_decision.evidence_text.strip():
                raise GeminiRankingJudgeEvidenceError(
                    f"Unranked entity {raw_decision.entity_id} must not have evidence"
                )
            return RankingJudgeDecision(
                entity_id=raw_decision.entity_id,
                position=None,
                evidence=[],
            )

        if not raw_decision.evidence_text.strip():
            raise GeminiRankingJudgeEvidenceError(
                f"Ranked entity {raw_decision.entity_id} has empty evidence"
            )
        evidence = GeminiRankingJudge._literal_evidence(
            raw_decision.entity_id,
            raw_decision.evidence_text,
            response_text,
        )
        return RankingJudgeDecision(
            entity_id=raw_decision.entity_id,
            position=raw_decision.position,
            evidence=[evidence],
        )

    @staticmethod
    def _localize_relation(
        raw_relation: RankingJudgeRawRelation,
        response_text: str,
    ) -> RankingRelation:
        if not raw_relation.evidence_text.strip():
            raise GeminiRankingJudgeEvidenceError(
                "Ranking relation has empty evidence"
            )
        evidence = GeminiRankingJudge._literal_evidence(
            raw_relation.ahead_entity_id,
            raw_relation.evidence_text,
            response_text,
        )
        return RankingRelation(
            ahead_entity_id=raw_relation.ahead_entity_id,
            behind_entity_id=raw_relation.behind_entity_id,
            evidence=[evidence],
        )

    @staticmethod
    def _literal_evidence(
        entity_id: object,
        evidence_text: str,
        response_text: str,
    ) -> RankingEvidence:
        try:
            start, end = locate_unique_model_evidence(response_text, evidence_text)
        except LiteralEvidenceError as exc:
            raise GeminiRankingJudgeEvidenceError(
                f"Evidence for {entity_id}: {exc}"
            ) from exc
        return RankingEvidence(start=start, end=end, text=response_text[start:end])
