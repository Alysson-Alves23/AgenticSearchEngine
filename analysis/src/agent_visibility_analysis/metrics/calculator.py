from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from uuid import UUID

from agent_visibility_analysis.metrics.model import (
    CompetitiveWinRate,
    EntityVisibilityMetrics,
    MetricCoverage,
    MetricExclusions,
    MetricSnapshot,
    MetricValue,
    canonical_document_sha256,
    scope_sha256,
)
from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    ConsolidatedProbeAnalysis,
)


class MetricsCalculationError(ValueError):
    """Raised when the selected consolidated inputs cannot form a scope."""


@dataclass(frozen=True)
class ConsolidatedMetricInput:
    """One exact persisted consolidated document and its database identity."""

    reference: AnalysisComponentReference
    document: ConsolidatedProbeAnalysis


@dataclass
class _MutableEntityMetrics:
    denominator: int = 0
    mentioned: int = 0
    recommended: int = 0
    top_1: int = 0
    top_3: int = 0
    cited: int = 0
    wins: int = 0
    losses: int = 0


class MetricsCalculator:
    """Pure deterministic calculator for the six Metrics v1 measures."""

    NAME = "visibility-metrics"
    VERSION = "1.0.0"

    def calculate(
        self,
        inputs: Sequence[ConsolidatedMetricInput],
    ) -> MetricSnapshot:
        ordered_inputs = self._validate_and_order_inputs(inputs)
        references = [item.reference for item in ordered_inputs]
        counts: dict[UUID, _MutableEntityMetrics] = {}
        for item in ordered_inputs:
            self._index_entities(item.document, counts)

        exclusions = MetricExclusions()
        eligible_probe_count = 0
        for item in ordered_inputs:
            reason = self._exclusion_reason(item.document)
            if reason is not None:
                setattr(exclusions, reason, getattr(exclusions, reason) + 1)
                continue

            eligible_probe_count += 1
            entity_by_id = {
                entity.entity_id: entity for entity in item.document.entities
            }
            for entity_id, entity in entity_by_id.items():
                entity_counts = counts[entity_id]
                entity_counts.denominator += 1
                if entity.mention.mentioned:
                    entity_counts.mentioned += 1
                if entity.recommendation.decision.value == "RECOMMENDED":
                    entity_counts.recommended += 1
                if entity.ranking.position == 1:
                    entity_counts.top_1 += 1
                if entity.ranking.position in (1, 2, 3):
                    entity_counts.top_3 += 1
                if entity.citation_support_indices:
                    entity_counts.cited += 1

            self._count_competitive_comparisons(item.document, counts)

        coverage = MetricCoverage(
            selected_probe_count=len(ordered_inputs),
            eligible_probe_count=eligible_probe_count,
            excluded_probe_count=exclusions.total,
            exclusions=exclusions,
        )
        entities = [
            self._build_entity_metrics(entity_id, counts[entity_id])
            for entity_id in sorted(counts, key=str)
        ]
        return MetricSnapshot(
            metric_set=MetricSnapshot.METRIC_SET,
            schema_version=MetricSnapshot.SCHEMA_VERSION,
            calculator=self.NAME,
            calculator_version=self.VERSION,
            scope_sha256=scope_sha256(
                references,
                calculator=self.NAME,
                calculator_version=self.VERSION,
                schema_version=MetricSnapshot.SCHEMA_VERSION,
            ),
            consolidated_analyses=references,
            coverage=coverage,
            entities=entities,
        )

    @classmethod
    def _validate_and_order_inputs(
        cls,
        inputs: Sequence[ConsolidatedMetricInput],
    ) -> list[ConsolidatedMetricInput]:
        ordered = sorted(
            inputs,
            key=lambda item: str(item.reference.analysis_id),
        )
        seen_ids: set[UUID] = set()
        seen_runs: set[UUID] = set()
        for item in ordered:
            reference = item.reference
            if reference.analysis_id in seen_ids:
                raise MetricsCalculationError(
                    "Metric scope contains duplicate consolidated analysis IDs"
                )
            seen_ids.add(reference.analysis_id)
            if reference.analysis_type != "consolidated_probe":
                raise MetricsCalculationError(
                    "Metric scope contains a non-consolidated analysis"
                )
            if item.document.ANALYSIS_TYPE != "consolidated_probe":
                raise MetricsCalculationError(
                    "Metric input document is not consolidated_probe"
                )
            if reference.document_sha256 != canonical_document_sha256(
                item.document
            ):
                raise MetricsCalculationError(
                    "Metric source document hash does not match its reference"
                )
            if item.document.run_id in seen_runs:
                raise MetricsCalculationError(
                    "Metric scope contains multiple consolidated analyses for "
                    f"run_id {item.document.run_id}"
                )
            seen_runs.add(item.document.run_id)
        return ordered

    @staticmethod
    def _index_entities(
        document: ConsolidatedProbeAnalysis,
        counts: dict[UUID, _MutableEntityMetrics],
    ) -> None:
        seen: set[UUID] = set()
        for entity in document.entities:
            if entity.entity_id in seen:
                raise MetricsCalculationError(
                    "Consolidated document contains duplicate entity_id "
                    f"{entity.entity_id}"
                )
            seen.add(entity.entity_id)
            nested_ids = (
                entity.mention.entity_id,
                entity.recommendation.entity_id,
                entity.perception.entity_id,
                entity.ranking.entity_id,
            )
            if any(nested_id != entity.entity_id for nested_id in nested_ids):
                raise MetricsCalculationError(
                    "Consolidated entity observation contains mismatched IDs"
                )
            counts.setdefault(entity.entity_id, _MutableEntityMetrics())

    @staticmethod
    def _exclusion_reason(
        document: ConsolidatedProbeAnalysis,
    ) -> str | None:
        status = document.normalization_status
        if status is NormalizationStatus.NO_RESPONSE:
            return "no_response"
        if status is NormalizationStatus.PARSE_ERROR:
            return "parse_error"
        if status is NormalizationStatus.UNSUPPORTED:
            return "unsupported"
        if not document.text_available:
            return "text_unavailable"
        return None

    @classmethod
    def _count_competitive_comparisons(
        cls,
        document: ConsolidatedProbeAnalysis,
        counts: dict[UUID, _MutableEntityMetrics],
    ) -> None:
        entity_by_id = {entity.entity_id: entity for entity in document.entities}
        observed_pairs: dict[tuple[UUID, UUID], UUID] = {}

        ranked = [
            (entity.entity_id, entity.ranking.position)
            for entity in document.entities
            if entity.ranking.position is not None
        ]
        for (first_id, first_position), (second_id, second_position) in combinations(
            ranked, 2
        ):
            assert first_position is not None
            assert second_position is not None
            if first_position == second_position:
                continue
            winner = (
                first_id if first_position < second_position else second_id
            )
            cls._record_pair(
                observed_pairs,
                first_id,
                second_id,
                winner,
            )

        for relation in document.ranking_relations:
            if relation.ahead_entity_id not in entity_by_id:
                raise MetricsCalculationError(
                    "Ranking relation references an unknown ahead entity"
                )
            if relation.behind_entity_id not in entity_by_id:
                raise MetricsCalculationError(
                    "Ranking relation references an unknown behind entity"
                )
            if relation.ahead_entity_id == relation.behind_entity_id:
                raise MetricsCalculationError(
                    "Ranking relation cannot compare an entity with itself"
                )
            cls._record_pair(
                observed_pairs,
                relation.ahead_entity_id,
                relation.behind_entity_id,
                relation.ahead_entity_id,
            )

        for pair, winner in observed_pairs.items():
            loser = pair[0] if pair[1] == winner else pair[1]
            counts[winner].wins += 1
            counts[loser].losses += 1

    @staticmethod
    def _record_pair(
        observed_pairs: dict[tuple[UUID, UUID], UUID],
        first_id: UUID,
        second_id: UUID,
        winner: UUID,
    ) -> None:
        pair: tuple[UUID, UUID] = (
            (first_id, second_id)
            if str(first_id) <= str(second_id)
            else (second_id, first_id)
        )
        previous_winner = observed_pairs.get(pair)
        if previous_winner is not None and previous_winner != winner:
            raise MetricsCalculationError(
                "Consolidated ranking contains contradictory pair evidence"
            )
        observed_pairs[pair] = winner

    @staticmethod
    def _build_entity_metrics(
        entity_id: UUID,
        counts: _MutableEntityMetrics,
    ) -> EntityVisibilityMetrics:
        denominator = counts.denominator
        return EntityVisibilityMetrics(
            entity_id=entity_id,
            eligible_probe_count=denominator,
            mention_share=MetricsCalculator._ratio(
                counts.mentioned, denominator
            ),
            recommendation_share=MetricsCalculator._ratio(
                counts.recommended, denominator
            ),
            top_1_share=MetricsCalculator._ratio(counts.top_1, denominator),
            top_3_share=MetricsCalculator._ratio(counts.top_3, denominator),
            citation_share=MetricsCalculator._ratio(counts.cited, denominator),
            competitive_win_rate=CompetitiveWinRate(
                wins=counts.wins,
                losses=counts.losses,
                comparisons=counts.wins + counts.losses,
                value=(
                    None
                    if counts.wins + counts.losses == 0
                    else counts.wins / (counts.wins + counts.losses)
                ),
            ),
        )

    @staticmethod
    def _ratio(numerator: int, denominator: int) -> MetricValue:
        return MetricValue(
            numerator=numerator,
            denominator=denominator,
            value=(None if denominator == 0 else numerator / denominator),
        )


__all__ = [
    "ConsolidatedMetricInput",
    "MetricsCalculationError",
    "MetricsCalculator",
]
