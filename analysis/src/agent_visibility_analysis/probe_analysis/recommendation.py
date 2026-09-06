from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.base import RecommendationJudge
from agent_visibility_analysis.probe_analysis.model import (
    EntityMentionAnalysis,
    EntityRecommendation,
    JudgeEntity,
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
    REPORTED_MODEL = None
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
        if text is None:
            entities = [
                self._empty_entity(entity.entity_id)
                for entity in mentions.entities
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
            decisions = self._judge_decisions(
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

        return RecommendationAnalysis(
            run_id=normalized.run_id,
            normalization_id=normalization_id,
            language=mentions.language,
            analyzer=self.NAME,
            analyzer_version=self.VERSION,
            judge=self._judge.NAME,
            judge_version=self._judge.VERSION,
            provider=self._judge.PROVIDER,
            requested_model=self._judge.REQUESTED_MODEL,
            reported_model=self._judge.REPORTED_MODEL,
            prompt_version=self._judge.PROMPT_VERSION,
            text_available=text is not None,
            entities=entities,
        )

    def _judge_decisions(
        self,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> dict[UUID, RecommendationJudgeDecision]:
        if not entities:
            return {}
        result = self._judge.judge(
            query=query,
            response_text=response_text,
            language=language,
            entities=entities,
        )
        return self._validate_result(result, response_text, entities)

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

        expected_ids = {entity.entity_id for entity in entities}
        decisions = result.decisions
        actual_ids = [decision.entity_id for decision in decisions]
        actual_id_set = set(actual_ids)
        if len(actual_ids) != len(actual_id_set):
            raise InvalidRecommendationJudgeResult(
                "Judge returned duplicate decisions for an entity"
            )
        unknown_ids = actual_id_set - expected_ids
        missing_ids = expected_ids - actual_id_set
        if unknown_ids or missing_ids:
            raise InvalidRecommendationJudgeResult(
                "Judge decisions must contain exactly the supplied entity ids"
            )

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
            if evidence.end <= evidence.start:
                raise InvalidRecommendationJudgeResult(
                    "Recommendation evidence span must be non-empty"
                )
            if evidence.end > len(response_text):
                raise InvalidRecommendationJudgeResult(
                    "Recommendation evidence span exceeds response text"
                )
            if response_text[evidence.start : evidence.end] != evidence.text:
                raise InvalidRecommendationJudgeResult(
                    "Recommendation evidence text does not match its span"
                )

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
