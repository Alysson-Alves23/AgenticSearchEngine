from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.base import PerceptionJudge
from agent_visibility_analysis.probe_analysis.judge_validation import (
    InvalidJudgeContract,
    validate_exact_entity_ids,
    validate_literal_span,
)
from agent_visibility_analysis.probe_analysis.model import (
    EntityMentionAnalysis,
    EntityPerception,
    JudgeEntity,
    JudgeExecutionMetadata,
    PerceptionAnalysis,
    PerceptionEvidence,
    PerceptionJudgeResult,
)


class InvalidPerceptionJudgeResult(ValueError):
    """Raised when a perception judge violates the analyzer contract."""


PerceptionJudgeFactory = Callable[
    [str, str, str, list[JudgeEntity]],
    PerceptionJudgeResult,
]


class FakePerceptionJudge:
    """Configurable judge used to test perception without an external model."""

    NAME = "fake-perception-judge"
    VERSION = "1.0.0"
    PROVIDER = "fake"
    REQUESTED_MODEL = "fake-model"
    PROMPT_VERSION = "fake-perception-prompt-1.0.0"

    def __init__(
        self,
        result: PerceptionJudgeResult | PerceptionJudgeFactory,
    ) -> None:
        self._result = result
        self.calls: list[tuple[str, str, str, list[JudgeEntity]]] = []

    def judge(
        self,
        *,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> PerceptionJudgeResult:
        self.calls.append((query, response_text, language, entities))
        if isinstance(self._result, PerceptionJudgeResult):
            return self._result.model_copy(deep=True)
        return self._result(query, response_text, language, entities)


class PerceptionAnalyzer:
    """Projects a provider-independent perception result into analysis."""

    NAME = "perception"
    VERSION = "1.0.0"

    def __init__(self, judge: PerceptionJudge) -> None:
        self._judge = judge

    def analyze(
        self,
        query: str,
        normalized: NormalizedProbe,
        mentions: EntityMentionAnalysis,
        *,
        normalization_id: UUID | None = None,
    ) -> PerceptionAnalysis:
        text = (
            normalized.response.text
            if normalized.response is not None and mentions.text_available
            else None
        )
        execution: JudgeExecutionMetadata | None = None
        if text is None:
            entities = [
                self._empty_entity(entity.entity_id) for entity in mentions.entities
            ]
        else:
            judge_entities = [
                JudgeEntity(
                    entity_id=entity.entity_id,
                    canonical_name=entity.canonical_name,
                    mentions=entity.mentions,
                )
                for entity in mentions.entities
                if entity.mentioned
            ]
            perceptions, execution = self._judge_perceptions(
                query,
                text,
                mentions.language,
                judge_entities,
            )
            entities = [
                (
                    perceptions[entity.entity_id]
                    if entity.mentioned
                    else self._empty_entity(entity.entity_id)
                )
                for entity in mentions.entities
            ]

        provenance = execution or JudgeExecutionMetadata(
            provider=self._judge.PROVIDER,
            requested_model=self._judge.REQUESTED_MODEL,
            reported_model=None,
            prompt_version=self._judge.PROMPT_VERSION,
        )
        return PerceptionAnalysis(
            run_id=normalized.run_id,
            normalization_id=normalization_id,
            context_id=mentions.context_id,
            context_sha256=mentions.context_sha256,
            schema_version=normalized.schema_version,
            normalization_status=normalized.status,
            language=mentions.language,
            analyzer=self.NAME,
            analyzer_version=self.VERSION,
            judge=self._judge.NAME,
            judge_version=self._judge.VERSION,
            provider=provenance.provider,
            requested_model=provenance.requested_model,
            reported_model=provenance.reported_model,
            prompt_version=provenance.prompt_version,
            text_available=text is not None,
            entities=entities,
        )

    def _judge_perceptions(
        self,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> tuple[dict[UUID, EntityPerception], JudgeExecutionMetadata | None]:
        if not entities:
            return {}, None
        result = self._judge.judge(
            query=query,
            response_text=response_text,
            language=language,
            entities=entities,
        )
        return (
            self._validate_result(result, response_text, entities),
            result.execution,
        )

    @staticmethod
    def _empty_entity(entity_id: UUID) -> EntityPerception:
        return EntityPerception(entity_id=entity_id, perceptions=[])

    @classmethod
    def _validate_result(
        cls,
        result: PerceptionJudgeResult,
        response_text: str,
        entities: list[JudgeEntity],
    ) -> dict[UUID, EntityPerception]:
        if not isinstance(result, PerceptionJudgeResult):
            raise InvalidPerceptionJudgeResult(
                "Judge result must be PerceptionJudgeResult"
            )

        returned_entities = result.entities
        actual_ids = [entity.entity_id for entity in returned_entities]
        try:
            validate_exact_entity_ids(
                actual_ids,
                {entity.entity_id for entity in entities},
                entity_label="entities",
            )
        except InvalidJudgeContract as exc:
            raise InvalidPerceptionJudgeResult(str(exc)) from exc

        for entity in returned_entities:
            for evidence in entity.perceptions:
                cls._validate_evidence(evidence, response_text)

        return {entity.entity_id: entity for entity in returned_entities}

    @staticmethod
    def _validate_evidence(
        evidence: PerceptionEvidence,
        response_text: str,
    ) -> None:
        try:
            validate_literal_span(
                start=evidence.start,
                end=evidence.end,
                text=evidence.text,
                response_text=response_text,
                evidence_label="Perception evidence",
            )
        except InvalidJudgeContract as exc:
            raise InvalidPerceptionJudgeResult(str(exc)) from exc
