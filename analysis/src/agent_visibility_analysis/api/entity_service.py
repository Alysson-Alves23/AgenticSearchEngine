from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from agent_visibility_analysis.api.run_query_service import (
    RunQueryService,
    SnapshotRunDetail,
)
from agent_visibility_analysis.api.snapshot_query_service import (
    ReadModelIntegrityError,
    SnapshotQueryService,
)
from agent_visibility_analysis.api.snapshot_summary_service import (
    NamedEntityMetric,
    project_named_entity_metrics,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationSourceObservation,
    CitationSupportAttribution,
    EntityRecommendation,
    PerceptionEvidence,
    RankingEvidence,
    RankingRelation,
    RecommendationEvidence,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


class SnapshotEntityNotFoundError(LookupError):
    """An entity is not monitored by the explicitly selected snapshot."""


class InvalidComparisonSelectionError(ValueError):
    """A comparison selection is duplicated or outside its supported size."""


@dataclass(frozen=True)
class AnalysisTrace:
    run_id: UUID
    consolidated_analysis: AnalysisComponentReference
    source_analysis: AnalysisComponentReference


@dataclass(frozen=True)
class EntityRunOccurrenceProjection:
    trace: AnalysisTrace
    normalization_id: UUID | None
    normalization_status: str
    mentioned: bool
    recommendation: EntityRecommendation
    ranking_position: int | None
    citation_support_count: int


@dataclass(frozen=True)
class RecommendationExampleProjection:
    trace: AnalysisTrace
    recommendation: EntityRecommendation
    evidence: RecommendationEvidence


@dataclass(frozen=True)
class PerceptionObservationProjection:
    trace: AnalysisTrace
    evidence: PerceptionEvidence


@dataclass(frozen=True)
class RankingObservationProjection:
    trace: AnalysisTrace
    position: int
    evidence: tuple[RankingEvidence, ...]


@dataclass(frozen=True)
class RankingRelationProjection:
    trace: AnalysisTrace
    relation: RankingRelation


@dataclass(frozen=True)
class CitationSupportProjection:
    trace: AnalysisTrace
    support: CitationSupportAttribution
    sources: tuple[CitationSourceObservation, ...]


@dataclass(frozen=True)
class EntityCollection:
    snapshot_id: UUID
    items: tuple[NamedEntityMetric, ...]


@dataclass(frozen=True)
class EntityDetail:
    snapshot_id: UUID
    entity: NamedEntityMetric
    run_occurrences: tuple[EntityRunOccurrenceProjection, ...]
    recommendation_examples: tuple[RecommendationExampleProjection, ...]
    perception_observations: tuple[PerceptionObservationProjection, ...]
    ranking_observations: tuple[RankingObservationProjection, ...]
    ranking_relations: tuple[RankingRelationProjection, ...]
    citation_support_observations: tuple[CitationSupportProjection, ...]


@dataclass(frozen=True)
class EntityComparison:
    snapshot_id: UUID
    entities: tuple[NamedEntityMetric, ...]
    direct_ranking_observations: tuple[RankingRelationProjection, ...]


class EntityQueryService:
    MIN_COMPARISON_ENTITIES = 2
    MAX_COMPARISON_ENTITIES = 5

    def __init__(
        self,
        snapshot_query_service: SnapshotQueryService,
        run_query_service: RunQueryService,
    ) -> None:
        self._snapshot_query_service = snapshot_query_service
        self._run_query_service = run_query_service

    def list_entities(self, snapshot_id: UUID) -> EntityCollection:
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        return EntityCollection(
            snapshot_id=snapshot_id,
            items=project_named_entity_metrics(scope),
        )

    def get_entity(self, snapshot_id: UUID, entity_id: UUID) -> EntityDetail:
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        metrics_by_id = {
            item.metrics.entity_id: item
            for item in project_named_entity_metrics(scope)
        }
        entity = metrics_by_id.get(entity_id)
        if entity is None:
            raise SnapshotEntityNotFoundError(str(entity_id))
        details = self._ordered_details(
            self._run_query_service.load_scope_details(scope)
        )
        return self._project_entity(snapshot_id, entity_id, entity, details)

    def compare_entities(
        self,
        snapshot_id: UUID,
        entity_ids: list[UUID],
    ) -> EntityComparison:
        if not (
            self.MIN_COMPARISON_ENTITIES
            <= len(entity_ids)
            <= self.MAX_COMPARISON_ENTITIES
        ) or len(set(entity_ids)) != len(entity_ids):
            raise InvalidComparisonSelectionError(
                "Select between two and five distinct entities"
            )
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        metrics_by_id = {
            item.metrics.entity_id: item
            for item in project_named_entity_metrics(scope)
        }
        missing = [
            entity_id
            for entity_id in entity_ids
            if entity_id not in metrics_by_id
        ]
        if missing:
            raise SnapshotEntityNotFoundError(str(missing[0]))

        selected = set(entity_ids)
        observations: list[RankingRelationProjection] = []
        for detail in self._ordered_details(
            self._run_query_service.load_scope_details(scope)
        ):
            ranking_source = detail.context.consolidated.document.sources.ranking
            trace = self._trace(detail, ranking_source)
            for relation in detail.atomic.ranking[1].relations:
                if (
                    relation.ahead_entity_id in selected
                    and relation.behind_entity_id in selected
                ):
                    observations.append(
                        RankingRelationProjection(
                            trace=trace,
                            relation=relation,
                        )
                    )
        return EntityComparison(
            snapshot_id=snapshot_id,
            entities=tuple(metrics_by_id[entity_id] for entity_id in entity_ids),
            direct_ranking_observations=tuple(observations),
        )

    def _project_entity(
        self,
        snapshot_id: UUID,
        entity_id: UUID,
        entity_metric: NamedEntityMetric,
        details: tuple[SnapshotRunDetail, ...],
    ) -> EntityDetail:
        occurrences: list[EntityRunOccurrenceProjection] = []
        recommendations: list[RecommendationExampleProjection] = []
        perceptions: list[PerceptionObservationProjection] = []
        rankings: list[RankingObservationProjection] = []
        relations: list[RankingRelationProjection] = []
        citation_supports: list[CitationSupportProjection] = []

        for detail in details:
            consolidated = detail.context.consolidated.document
            observation = next(
                (
                    item
                    for item in consolidated.entities
                    if item.entity_id == entity_id
                ),
                None,
            )
            if observation is None:
                continue
            mention_trace = self._trace(
                detail,
                consolidated.sources.entity_mention,
            )
            occurrences.append(
                EntityRunOccurrenceProjection(
                    trace=mention_trace,
                    normalization_id=consolidated.normalization_id,
                    normalization_status=consolidated.normalization_status.value,
                    mentioned=observation.mention.mentioned,
                    recommendation=observation.recommendation,
                    ranking_position=observation.ranking.position,
                    citation_support_count=len(observation.citation_support_indices),
                )
            )

            recommendation_trace = self._trace(
                detail,
                consolidated.sources.recommendation,
            )
            recommendations.extend(
                RecommendationExampleProjection(
                    trace=recommendation_trace,
                    recommendation=observation.recommendation,
                    evidence=evidence,
                )
                for evidence in observation.recommendation.evidence
            )
            perception_trace = self._trace(
                detail,
                consolidated.sources.perception,
            )
            perceptions.extend(
                PerceptionObservationProjection(
                    trace=perception_trace,
                    evidence=evidence,
                )
                for evidence in observation.perception.perceptions
            )
            if observation.ranking.position is not None:
                rankings.append(
                    RankingObservationProjection(
                        trace=self._trace(
                            detail,
                            consolidated.sources.ranking,
                        ),
                        position=observation.ranking.position,
                        evidence=tuple(observation.ranking.evidence),
                    )
                )
            ranking_trace = self._trace(
                detail,
                consolidated.sources.ranking,
            )
            relations.extend(
                RankingRelationProjection(
                    trace=ranking_trace,
                    relation=relation,
                )
                for relation in consolidated.ranking_relations
                if entity_id
                in (relation.ahead_entity_id, relation.behind_entity_id)
            )

            source_by_index = {
                source.source_index: source for source in consolidated.citations
            }
            citation_trace = self._trace(
                detail,
                consolidated.sources.citation_attribution,
            )
            for support in consolidated.citation_supports:
                if entity_id not in support.entity_ids:
                    continue
                if any(
                    source_index not in source_by_index
                    for source_index in support.source_indices
                ):
                    raise ReadModelIntegrityError(
                        "Citation support references a missing source"
                    )
                citation_supports.append(
                    CitationSupportProjection(
                        trace=citation_trace,
                        support=support,
                        sources=tuple(
                            source_by_index[source_index]
                            for source_index in support.source_indices
                        ),
                    )
                )

        return EntityDetail(
            snapshot_id=snapshot_id,
            entity=entity_metric,
            run_occurrences=tuple(occurrences),
            recommendation_examples=tuple(recommendations),
            perception_observations=tuple(perceptions),
            ranking_observations=tuple(rankings),
            ranking_relations=tuple(relations),
            citation_support_observations=tuple(citation_supports),
        )

    @staticmethod
    def _ordered_details(
        details: tuple[SnapshotRunDetail, ...],
    ) -> tuple[SnapshotRunDetail, ...]:
        return tuple(
            sorted(
                details,
                key=lambda item: (
                    item.context.capture.created_at,
                    item.context.capture.id,
                ),
                reverse=True,
            )
        )

    @staticmethod
    def _trace(
        detail: SnapshotRunDetail,
        source: AnalysisComponentReference,
    ) -> AnalysisTrace:
        consolidated = detail.context.consolidated
        return AnalysisTrace(
            run_id=consolidated.document.run_id,
            consolidated_analysis=EntityQueryService._reference(
                consolidated.persisted
            ),
            source_analysis=source,
        )

    @staticmethod
    def _reference(
        persisted: PersistedProbeAnalysis,
    ) -> AnalysisComponentReference:
        return AnalysisComponentReference(
            analysis_id=persisted.id,
            analysis_type=persisted.analysis_type,
            document_sha256=persisted.document_sha256,
        )


__all__ = [
    "EntityCollection",
    "EntityComparison",
    "EntityDetail",
    "EntityQueryService",
    "InvalidComparisonSelectionError",
    "SnapshotEntityNotFoundError",
]
