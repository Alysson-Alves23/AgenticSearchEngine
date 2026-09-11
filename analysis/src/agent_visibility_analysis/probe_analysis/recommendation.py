from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.base import RecommendationJudge
from agent_visibility_analysis.probe_analysis.judge_validation import (
    InvalidJudgeContract,
    validate_exact_entity_ids,
    validate_literal_span,
)
from agent_visibility_analysis.probe_analysis.model import (
    EntityMentionAnalysis,
    EntityRecommendation,
    JudgeEntity,
    JudgeExecutionMetadata,
    RecommendationAnalysis,
    RecommendationDecision,
    RecommendationJudgeDecision,
    RecommendationJudgeResult,
    RecommendationStrength,
)


class InvalidRecommendationJudgeResult(ValueError):
    """Raised when a judge response violates the analyzer contract."""


JudgeFactory = Callable[
    [str, str, str, list[JudgeEntity]],
    RecommendationJudgeResult,
]


class FakeRecommendationJudge:
    """Configurable judge used to test the analyzer without an external model."""

    NAME = "fake-recommendation-judge"
    VERSION = "1.0.0"
    PROVIDER = "fake"
    REQUESTED_MODEL = "fake-model"
    PROMPT_VERSION = "fake-prompt-1.0.0"

    def __init__(
        self,
        result: RecommendationJudgeResult | JudgeFactory,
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
    ) -> RecommendationJudgeResult:
        self.calls.append((query, response_text, language, entities))
        if isinstance(self._result, RecommendationJudgeResult):
            return self._result.model_copy(deep=True)
        return self._result(query, response_text, language, entities)


class RecommendationAnalyzer:
    """Projects a provider-independent judge result into semantic analysis."""

    NAME = "recommendation"
    VERSION = "1.0.0"

    def __init__(self, judge: RecommendationJudge) -> None:
        self._judge = judge

    def analyze(
        self,
        query: str,
        normalized: NormalizedProbe,
        mentions: EntityMentionAnalysis,
        *,
        normalization_id: UUID | None = None,
    ) -> RecommendationAnalysis:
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
            decisions, execution = self._judge_decisions(
                query,
                text,
                mentions.language,
                judge_entities,
            )
            entities = [
                (
                    self._to_entity_recommendation(decisions[entity.entity_id])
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
        return RecommendationAnalysis(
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

    def _judge_decisions(
        self,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> tuple[dict[UUID, RecommendationJudgeDecision], JudgeExecutionMetadata | None]:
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
    def _empty_entity(entity_id: UUID) -> EntityRecommendation:
        return EntityRecommendation(
            entity_id=entity_id,
            decision=RecommendationDecision.NEUTRAL,
            strength=RecommendationStrength.NONE,
            explicitly_recommended=False,
            explicitly_discouraged=False,
            evidence=[],
        )

    @classmethod
    def _validate_result(
        cls,
        result: RecommendationJudgeResult,
        response_text: str,
        entities: list[JudgeEntity],
    ) -> dict[UUID, RecommendationJudgeDecision]:
        if not isinstance(result, RecommendationJudgeResult):
            raise InvalidRecommendationJudgeResult(
                "Judge result must be RecommendationJudgeResult"
            )

        decisions = result.decisions
        actual_ids = [decision.entity_id for decision in decisions]
        try:
            validate_exact_entity_ids(
                actual_ids,
                {entity.entity_id for entity in entities},
                entity_label="decisions",
            )
        except InvalidJudgeContract as exc:
            raise InvalidRecommendationJudgeResult(str(exc)) from exc

        for decision in decisions:
            cls._validate_decision(decision, response_text)
        return {decision.entity_id: decision for decision in decisions}

    @staticmethod
    def _validate_decision(
        decision: RecommendationJudgeDecision,
        response_text: str,
    ) -> None:
        if not decision.evidence:
            raise InvalidRecommendationJudgeResult(
                f"Decision for {decision.entity_id} has no textual evidence"
            )

        if decision.decision is RecommendationDecision.RECOMMENDED:
            if decision.strength is RecommendationStrength.NONE:
                raise InvalidRecommendationJudgeResult(
                    "RECOMMENDED decisions require PRIMARY or ALTERNATIVE strength"
                )
        elif decision.strength is not RecommendationStrength.NONE:
            raise InvalidRecommendationJudgeResult(
                "Only RECOMMENDED decisions may have a recommendation strength"
            )

        for evidence in decision.evidence:
            try:
                validate_literal_span(
                    start=evidence.start,
                    end=evidence.end,
                    text=evidence.text,
                    response_text=response_text,
                    evidence_label="Recommendation evidence",
                )
            except InvalidJudgeContract as exc:
                raise InvalidRecommendationJudgeResult(str(exc)) from exc

    @staticmethod
    def _to_entity_recommendation(
        decision: RecommendationJudgeDecision,
    ) -> EntityRecommendation:
        return EntityRecommendation(
            entity_id=decision.entity_id,
            decision=decision.decision,
            strength=decision.strength,
            explicitly_recommended=(
                decision.decision is RecommendationDecision.RECOMMENDED
            ),
            explicitly_discouraged=(
                decision.decision is RecommendationDecision.DISCOURAGED
            ),
            evidence=decision.evidence,
        )
