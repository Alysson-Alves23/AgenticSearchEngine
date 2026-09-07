from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.base import RankingJudge
from agent_visibility_analysis.probe_analysis.judge_validation import (
    InvalidJudgeContract,
    validate_exact_entity_ids,
    validate_literal_span,
)
from agent_visibility_analysis.probe_analysis.model import (
    EntityMentionAnalysis,
    EntityRanking,
    JudgeEntity,
    JudgeExecutionMetadata,
    RankingAnalysis,
    RankingEvidence,
    RankingJudgeDecision,
    RankingJudgeResult,
    RankingRelation,
)


class InvalidRankingJudgeResult(ValueError):
    """Raised when a ranking judge response violates the analyzer contract."""


RankingJudgeFactory = Callable[
    [str, str, str, list[JudgeEntity]],
    RankingJudgeResult,
]


class FakeRankingJudge:
    """Configurable judge used to test ranking without an external model."""

    NAME = "fake-ranking-judge"
    VERSION = "1.0.0"
    PROVIDER = "fake"
    REQUESTED_MODEL = "fake-model"
    PROMPT_VERSION = "fake-ranking-prompt-1.0.0"

    def __init__(
        self,
        result: RankingJudgeResult | RankingJudgeFactory,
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
    ) -> RankingJudgeResult:
        self.calls.append((query, response_text, language, entities))
        if isinstance(self._result, RankingJudgeResult):
            return self._result.model_copy(deep=True)
        return self._result(query, response_text, language, entities)


class RankingAnalyzer:
    """Projects explicit position observations into a ranking analysis."""

    NAME = "ranking"
    VERSION = "1.0.0"

    def __init__(self, judge: RankingJudge) -> None:
        self._judge = judge

    def analyze(
        self,
        query: str,
        normalized: NormalizedProbe,
        mentions: EntityMentionAnalysis,
        *,
        normalization_id: UUID | None = None,
    ) -> RankingAnalysis:
        text = (
            normalized.response.text
            if normalized.response is not None and mentions.text_available
            else None
        )
        execution: JudgeExecutionMetadata | None = None
        if text is None:
            relations: list[RankingRelation] = []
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
            decisions, relations, execution = self._judge_decisions(
                query,
                text,
                mentions.language,
                judge_entities,
            )
            entities = [
                (
                    self._to_entity_ranking(decisions[entity.entity_id])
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
        return RankingAnalysis(
            run_id=normalized.run_id,
            normalization_id=normalization_id,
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
            relations=relations,
        )

    def _judge_decisions(
        self,
        query: str,
        response_text: str,
        language: str,
        entities: list[JudgeEntity],
    ) -> tuple[
        dict[UUID, RankingJudgeDecision],
        list[RankingRelation],
        JudgeExecutionMetadata | None,
    ]:
        if not entities:
            return {}, [], None
        result = self._judge.judge(
            query=query,
            response_text=response_text,
            language=language,
            entities=entities,
        )
        decisions, relations = self._validate_result(result, response_text, entities)
        return (
            decisions,
            relations,
            result.execution,
        )

    @staticmethod
    def _empty_entity(entity_id: UUID) -> EntityRanking:
        return EntityRanking(
            entity_id=entity_id,
            position=None,
            explicitly_ranked=False,
            evidence=[],
        )

    @classmethod
    def _validate_result(
        cls,
        result: RankingJudgeResult,
        response_text: str,
        entities: list[JudgeEntity],
    ) -> tuple[dict[UUID, RankingJudgeDecision], list[RankingRelation]]:
        if not isinstance(result, RankingJudgeResult):
            raise InvalidRankingJudgeResult(
                "Judge result must be RankingJudgeResult"
            )

        decisions = result.decisions
        try:
            validate_exact_entity_ids(
                [decision.entity_id for decision in decisions],
                {entity.entity_id for entity in entities},
                entity_label="decisions",
            )
        except InvalidJudgeContract as exc:
            raise InvalidRankingJudgeResult(str(exc)) from exc

        positions: dict[int, UUID] = {}
        absolute_positions: dict[UUID, int] = {}
        for decision in decisions:
            cls._validate_decision(decision, response_text)
            if decision.position is not None:
                previous = positions.get(decision.position)
                if previous is not None:
                    raise InvalidRankingJudgeResult(
                        "Two entities cannot share a ranking position in v1: "
                        f"{previous} and {decision.entity_id}"
                    )
                positions[decision.position] = decision.entity_id
                absolute_positions[decision.entity_id] = decision.position

        expected_ids = {entity.entity_id for entity in entities}
        relations: list[RankingRelation] = []
        seen_relations: set[tuple[UUID, UUID]] = set()
        for relation in result.relations:
            if relation.ahead_entity_id not in expected_ids:
                raise InvalidRankingJudgeResult(
                    "Unknown ahead entity in ranking relation: "
                    f"{relation.ahead_entity_id}"
                )
            if relation.behind_entity_id not in expected_ids:
                raise InvalidRankingJudgeResult(
                    "Unknown behind entity in ranking relation: "
                    f"{relation.behind_entity_id}"
                )
            if relation.ahead_entity_id == relation.behind_entity_id:
                raise InvalidRankingJudgeResult(
                    "Ranking relation cannot reference the same entity twice"
                )

            key = (relation.ahead_entity_id, relation.behind_entity_id)
            reverse_key = (relation.behind_entity_id, relation.ahead_entity_id)
            if key in seen_relations or reverse_key in seen_relations:
                raise InvalidRankingJudgeResult(
                    "Ranking relations must not be duplicated or contradictory"
                )
            if not relation.evidence:
                raise InvalidRankingJudgeResult(
                    "Ranking relation must contain evidence"
                )
            for evidence in relation.evidence:
                try:
                    validate_literal_span(
                        start=evidence.start,
                        end=evidence.end,
                        text=evidence.text,
                        response_text=response_text,
                        evidence_label="Ranking relation evidence",
                    )
                except InvalidJudgeContract as exc:
                    raise InvalidRankingJudgeResult(str(exc)) from exc

            ahead_position = absolute_positions.get(relation.ahead_entity_id)
            behind_position = absolute_positions.get(relation.behind_entity_id)
            if (
                ahead_position is not None
                and behind_position is not None
                and ahead_position >= behind_position
            ):
                raise InvalidRankingJudgeResult(
                    "Ranking relation contradicts absolute positions"
                )

            seen_relations.add(key)
            relations.append(relation.model_copy(deep=True))

        cls._validate_relation_graph(relations, absolute_positions)
        return {decision.entity_id: decision for decision in decisions}, relations

    @staticmethod
    def _validate_relation_graph(
        relations: list[RankingRelation],
        absolute_positions: dict[UUID, int],
    ) -> None:
        graph: dict[UUID, set[UUID]] = {}
        absolute_entities = list(absolute_positions.items())
        for ahead_entity_id, ahead_position in absolute_entities:
            for behind_entity_id, behind_position in absolute_entities:
                if ahead_position < behind_position:
                    graph.setdefault(ahead_entity_id, set()).add(
                        behind_entity_id
                    )
                    graph.setdefault(behind_entity_id, set())

        for relation in relations:
            graph.setdefault(relation.ahead_entity_id, set()).add(
                relation.behind_entity_id
            )
            graph.setdefault(relation.behind_entity_id, set())

        visiting: set[UUID] = set()
        visited: set[UUID] = set()

        def visit(entity_id: UUID) -> None:
            if entity_id in visiting:
                raise InvalidRankingJudgeResult(
                    "Ranking relations must form an acyclic graph"
                )
            if entity_id in visited:
                return

            visiting.add(entity_id)
            for behind_entity_id in graph[entity_id]:
                visit(behind_entity_id)
            visiting.remove(entity_id)
            visited.add(entity_id)

        for entity_id in graph:
            visit(entity_id)

        top_entity_id = next(
            (
                entity_id
                for entity_id, position in absolute_positions.items()
                if position == 1
            ),
            None,
        )
        if top_entity_id is None:
            return

        reverse_graph: dict[UUID, set[UUID]] = {}
        for ahead_entity_id, behind_entities in graph.items():
            for behind_entity_id in behind_entities:
                reverse_graph.setdefault(behind_entity_id, set()).add(
                    ahead_entity_id
                )

        predecessors = set(reverse_graph.get(top_entity_id, set()))
        pending = list(predecessors)
        while pending:
            entity_id = pending.pop()
            for predecessor in reverse_graph.get(entity_id, set()):
                if predecessor not in predecessors:
                    predecessors.add(predecessor)
                    pending.append(predecessor)

        if predecessors:
            raise InvalidRankingJudgeResult(
                "No entity may precede absolute ranking position 1"
            )

    @staticmethod
    def _validate_decision(
        decision: RankingJudgeDecision,
        response_text: str,
    ) -> None:
        if decision.position is None:
            if decision.evidence:
                raise InvalidRankingJudgeResult(
                    "Unranked decisions cannot contain ranking evidence"
                )
            return

        if not decision.evidence:
            raise InvalidRankingJudgeResult(
                f"Ranked decision for {decision.entity_id} has no evidence"
            )
        for evidence in decision.evidence:
            try:
                validate_literal_span(
                    start=evidence.start,
                    end=evidence.end,
                    text=evidence.text,
                    response_text=response_text,
                    evidence_label="Ranking evidence",
                )
            except InvalidJudgeContract as exc:
                raise InvalidRankingJudgeResult(str(exc)) from exc

    @staticmethod
    def _to_entity_ranking(
        decision: RankingJudgeDecision,
    ) -> EntityRanking:
        return EntityRanking(
            entity_id=decision.entity_id,
            position=decision.position,
            explicitly_ranked=decision.position is not None,
            evidence=[
                RankingEvidence.model_validate(evidence.model_dump())
                for evidence in decision.evidence
            ],
        )
