from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID

import orjson

from agent_visibility_analysis.api.evidence_types import EvidenceType
from agent_visibility_analysis.api.pagination import (
    EvidenceCursor,
    InvalidCursorError,
    decode_evidence_cursor,
    encode_evidence_cursor,
)
from agent_visibility_analysis.api.run_query_service import (
    RunQueryService,
    SnapshotRunDetail,
)
from agent_visibility_analysis.api.snapshot_query_service import (
    ReadModelIntegrityError,
    SnapshotQueryService,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationSourceObservation,
    CitationSupportAttribution,
    CitationSupportLocalizationStatus,
    PerceptionEvidence,
    PerceptionPolarity,
    RankingEvidence,
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


class EvidenceScopeTooLargeError(ValueError):
    """The bounded v1 in-process projection cannot safely serve this scope."""


@dataclass(frozen=True)
class EvidenceFilters:
    entity_id: UUID | None = None
    evidence_type: EvidenceType | None = None
    polarity: PerceptionPolarity | None = None
    provider: str | None = None
    model: str | None = None
    run_id: UUID | None = None


@dataclass(frozen=True)
class EvidenceProjection:
    item_key: str
    created_at: datetime
    run_id: UUID
    entity_id: UUID | None
    entity_ids: tuple[UUID, ...]
    evidence_type: EvidenceType
    start: int | None
    end: int | None
    text: str | None
    language: str
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    consolidated_analysis: AnalysisComponentReference
    source_analysis: PersistedProbeAnalysis
    recommendation_decision: RecommendationDecision | None = None
    recommendation_strength: RecommendationStrength | None = None
    polarity: PerceptionPolarity | None = None
    position: int | None = None
    ahead_entity_id: UUID | None = None
    behind_entity_id: UUID | None = None
    support_index: int | None = None
    source_indices: tuple[int, ...] = ()
    sources: tuple[CitationSourceObservation, ...] = ()
    localization_status: CitationSupportLocalizationStatus | None = None


@dataclass(frozen=True)
class EvidencePage:
    items: tuple[EvidenceProjection, ...]
    next_cursor: str | None


class EvidenceQueryService:
    MAX_SCOPE_RUNS = 2_000
    MAX_EVIDENCE_PER_RUN = 10_000

    def __init__(
        self,
        snapshot_query_service: SnapshotQueryService,
        run_query_service: RunQueryService,
    ) -> None:
        self._snapshot_query_service = snapshot_query_service
        self._run_query_service = run_query_service

    def list_evidence(
        self,
        snapshot_id: UUID,
        *,
        limit: int,
        cursor: str | None,
        filters: EvidenceFilters,
    ) -> EvidencePage:
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        if len(scope.consolidated) > self.MAX_SCOPE_RUNS:
            raise EvidenceScopeTooLargeError(
                "Snapshot exceeds the v1 evidence projection run limit"
            )
        filter_sha256 = self._filter_sha256(filters)
        decoded = decode_evidence_cursor(cursor) if cursor is not None else None
        if decoded is not None and (
            decoded.snapshot_id != snapshot_id
            or decoded.filter_sha256 != filter_sha256
        ):
            raise InvalidCursorError(
                "The pagination cursor does not match this evidence query"
            )

        details = sorted(
            self._run_query_service.load_scope_details(scope),
            key=lambda item: (
                item.context.capture.created_at,
                item.context.capture.id,
            ),
            reverse=True,
        )
        selected: list[EvidenceProjection] = []
        cursor_found = decoded is None
        for detail in details:
            projected = self._project_run(detail)
            if len(projected) > self.MAX_EVIDENCE_PER_RUN:
                raise EvidenceScopeTooLargeError(
                    "Run exceeds the v1 evidence projection item limit"
                )
            for item in projected:
                if not self._matches(item, filters):
                    continue
                if not cursor_found:
                    if self._matches_cursor(item, decoded):
                        cursor_found = True
                    continue
                selected.append(item)
                if len(selected) > limit:
                    break
            if len(selected) > limit:
                break
        if not cursor_found:
            raise InvalidCursorError(
                "The pagination cursor is not present in this evidence scope"
            )

        has_more = len(selected) > limit
        items = selected[:limit]
        next_cursor = None
        if has_more and items:
            last = items[-1]
            next_cursor = encode_evidence_cursor(
                EvidenceCursor(
                    snapshot_id=snapshot_id,
                    created_at=last.created_at,
                    run_id=last.run_id,
                    item_key=last.item_key,
                    filter_sha256=filter_sha256,
                )
            )
        return EvidencePage(items=tuple(items), next_cursor=next_cursor)

    def _project_run(
        self,
        detail: SnapshotRunDetail,
    ) -> tuple[EvidenceProjection, ...]:
        context = detail.context
        created_at = context.capture.created_at
        target = (
            context.normalization.document.target
            if context.normalization is not None
            else None
        )
        provider = target.provider if target is not None else context.capture.provider
        surface = target.surface if target is not None else context.capture.surface
        requested_model = (
            target.requested_model
            if target is not None
            else context.capture.requested_model
        )
        reported_model = (
            target.reported_model
            if target is not None
            else context.capture.reported_model
        )
        consolidated_reference = AnalysisComponentReference(
            analysis_id=context.consolidated.persisted.id,
            analysis_type=context.consolidated.persisted.analysis_type,
            document_sha256=context.consolidated.persisted.document_sha256,
        )
        items: list[EvidenceProjection] = []

        recommendation_source, recommendation = detail.atomic.recommendation
        for recommended_entity in recommendation.entities:
            for index, recommendation_evidence in enumerate(
                recommended_entity.evidence
            ):
                items.append(
                    self._literal_item(
                        key=(
                            f"1:recommendation:{recommended_entity.entity_id}:"
                            f"{index:08d}"
                        ),
                        created_at=created_at,
                        entity_id=recommended_entity.entity_id,
                        evidence_type=EvidenceType.RECOMMENDATION,
                        evidence=recommendation_evidence,
                        detail=detail,
                        consolidated_reference=consolidated_reference,
                        source=recommendation_source,
                        provider=provider,
                        surface=surface,
                        requested_model=requested_model,
                        reported_model=reported_model,
                        recommendation_decision=recommended_entity.decision,
                        recommendation_strength=recommended_entity.strength,
                    )
                )

        perception_source, perception = detail.atomic.perception
        for perceived_entity in perception.entities:
            for index, perception_evidence in enumerate(
                perceived_entity.perceptions
            ):
                items.append(
                    self._literal_item(
                        key=(
                            f"2:perception:{perceived_entity.entity_id}:"
                            f"{index:08d}"
                        ),
                        created_at=created_at,
                        entity_id=perceived_entity.entity_id,
                        evidence_type=EvidenceType.PERCEPTION,
                        evidence=perception_evidence,
                        detail=detail,
                        consolidated_reference=consolidated_reference,
                        source=perception_source,
                        provider=provider,
                        surface=surface,
                        requested_model=requested_model,
                        reported_model=reported_model,
                        polarity=perception_evidence.polarity,
                    )
                )

        ranking_source, ranking = detail.atomic.ranking
        for ranked_entity in ranking.entities:
            if ranked_entity.position is None:
                continue
            for index, ranking_evidence in enumerate(ranked_entity.evidence):
                items.append(
                    self._literal_item(
                        key=f"3:ranking:{ranked_entity.entity_id}:{index:08d}",
                        created_at=created_at,
                        entity_id=ranked_entity.entity_id,
                        evidence_type=EvidenceType.RANKING,
                        evidence=ranking_evidence,
                        detail=detail,
                        consolidated_reference=consolidated_reference,
                        source=ranking_source,
                        provider=provider,
                        surface=surface,
                        requested_model=requested_model,
                        reported_model=reported_model,
                        position=ranked_entity.position,
                    )
                )
        for relation_index, relation in enumerate(ranking.relations):
            for evidence_index, relation_evidence in enumerate(
                relation.evidence
            ):
                items.append(
                    self._literal_item(
                        key=(
                            "4:ranking-relation:"
                            f"{relation.ahead_entity_id}:"
                            f"{relation.behind_entity_id}:"
                            f"{relation_index:08d}:{evidence_index:08d}"
                        ),
                        created_at=created_at,
                        entity_id=relation.ahead_entity_id,
                        entity_ids=(
                            relation.ahead_entity_id,
                            relation.behind_entity_id,
                        ),
                        evidence_type=EvidenceType.RANKING_RELATION,
                        evidence=relation_evidence,
                        detail=detail,
                        consolidated_reference=consolidated_reference,
                        source=ranking_source,
                        provider=provider,
                        surface=surface,
                        requested_model=requested_model,
                        reported_model=reported_model,
                        ahead_entity_id=relation.ahead_entity_id,
                        behind_entity_id=relation.behind_entity_id,
                    )
                )

        citation_source, citation = detail.atomic.citation_attribution
        source_by_index = {
            source.source_index: source for source in citation.citations
        }
        for support in citation.supports:
            if any(
                index not in source_by_index for index in support.source_indices
            ):
                raise ReadModelIntegrityError(
                    "Citation support references a missing source"
                )
            attributed_entities: tuple[UUID | None, ...] = (
                tuple(support.entity_ids) if support.entity_ids else (None,)
            )
            for entity_id in attributed_entities:
                entity_key = str(entity_id) if entity_id is not None else "none"
                items.append(
                    self._citation_item(
                        key=(
                            f"5:citation:{support.support_index:08d}:"
                            f"{entity_key}"
                        ),
                        created_at=created_at,
                        entity_id=entity_id,
                        support=support,
                        sources=tuple(
                            source_by_index[index]
                            for index in support.source_indices
                        ),
                        detail=detail,
                        consolidated_reference=consolidated_reference,
                        source=citation_source,
                        provider=provider,
                        surface=surface,
                        requested_model=requested_model,
                        reported_model=reported_model,
                    )
                )

        ordered = sorted(items, key=lambda item: item.item_key)
        if len({item.item_key for item in ordered}) != len(ordered):
            raise ReadModelIntegrityError(
                "Evidence projection contains duplicate stable item keys"
            )
        return tuple(ordered)

    @staticmethod
    def _literal_item(
        *,
        key: str,
        created_at: datetime,
        entity_id: UUID,
        evidence_type: EvidenceType,
        evidence: RecommendationEvidence | PerceptionEvidence | RankingEvidence,
        detail: SnapshotRunDetail,
        consolidated_reference: AnalysisComponentReference,
        source: PersistedProbeAnalysis,
        provider: str,
        surface: str,
        requested_model: str,
        reported_model: str | None,
        entity_ids: tuple[UUID, ...] | None = None,
        recommendation_decision: RecommendationDecision | None = None,
        recommendation_strength: RecommendationStrength | None = None,
        polarity: PerceptionPolarity | None = None,
        position: int | None = None,
        ahead_entity_id: UUID | None = None,
        behind_entity_id: UUID | None = None,
    ) -> EvidenceProjection:
        return EvidenceProjection(
            item_key=key,
            created_at=created_at,
            run_id=detail.context.consolidated.document.run_id,
            entity_id=entity_id,
            entity_ids=entity_ids or (entity_id,),
            evidence_type=evidence_type,
            start=evidence.start,
            end=evidence.end,
            text=evidence.text,
            language=detail.context.consolidated.document.language,
            provider=provider,
            surface=surface,
            requested_model=requested_model,
            reported_model=reported_model,
            consolidated_analysis=consolidated_reference,
            source_analysis=source,
            recommendation_decision=recommendation_decision,
            recommendation_strength=recommendation_strength,
            polarity=polarity,
            position=position,
            ahead_entity_id=ahead_entity_id,
            behind_entity_id=behind_entity_id,
        )

    @staticmethod
    def _citation_item(
        *,
        key: str,
        created_at: datetime,
        entity_id: UUID | None,
        support: CitationSupportAttribution,
        sources: tuple[CitationSourceObservation, ...],
        detail: SnapshotRunDetail,
        consolidated_reference: AnalysisComponentReference,
        source: PersistedProbeAnalysis,
        provider: str,
        surface: str,
        requested_model: str,
        reported_model: str | None,
    ) -> EvidenceProjection:
        return EvidenceProjection(
            item_key=key,
            created_at=created_at,
            run_id=detail.context.consolidated.document.run_id,
            entity_id=entity_id,
            entity_ids=tuple(support.entity_ids),
            evidence_type=EvidenceType.CITATION,
            start=support.start,
            end=support.end,
            text=support.text,
            language=detail.context.consolidated.document.language,
            provider=provider,
            surface=surface,
            requested_model=requested_model,
            reported_model=reported_model,
            consolidated_analysis=consolidated_reference,
            source_analysis=source,
            support_index=support.support_index,
            source_indices=tuple(support.source_indices),
            sources=sources,
            localization_status=support.localization_status,
        )

    @staticmethod
    def _matches(
        item: EvidenceProjection,
        filters: EvidenceFilters,
    ) -> bool:
        if filters.entity_id is not None and filters.entity_id not in item.entity_ids:
            return False
        if (
            filters.evidence_type is not None
            and item.evidence_type is not filters.evidence_type
        ):
            return False
        if filters.polarity is not None and item.polarity is not filters.polarity:
            return False
        if filters.provider is not None and item.provider != filters.provider:
            return False
        if filters.model is not None and item.requested_model != filters.model:
            return False
        return filters.run_id is None or item.run_id == filters.run_id

    @staticmethod
    def _matches_cursor(
        item: EvidenceProjection,
        cursor: EvidenceCursor | None,
    ) -> bool:
        return cursor is not None and (
            item.created_at,
            item.run_id,
            item.item_key,
        ) == (cursor.created_at, cursor.run_id, cursor.item_key)

    @staticmethod
    def _filter_sha256(filters: EvidenceFilters) -> str:
        payload = {
            "entity_id": (
                str(filters.entity_id) if filters.entity_id is not None else None
            ),
            "evidence_type": (
                filters.evidence_type.value
                if filters.evidence_type is not None
                else None
            ),
            "polarity": (
                filters.polarity.value if filters.polarity is not None else None
            ),
            "provider": filters.provider,
            "model": filters.model,
            "run_id": str(filters.run_id) if filters.run_id is not None else None,
        }
        return sha256(
            orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()


__all__ = [
    "EvidenceFilters",
    "EvidencePage",
    "EvidenceProjection",
    "EvidenceQueryService",
    "EvidenceScopeTooLargeError",
]


