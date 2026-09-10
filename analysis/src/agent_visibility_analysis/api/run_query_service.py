from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Protocol, cast
from uuid import UUID

import orjson
from pydantic import BaseModel, ValidationError

from agent_visibility_analysis.api.pagination import (
    InvalidCursorError,
    RunCursor,
    decode_run_cursor,
    encode_run_cursor,
)
from agent_visibility_analysis.api.read_repository import (
    CaptureRunRead,
    PersistedNormalizationRead,
    ReadRepositoryDataError,
)
from agent_visibility_analysis.api.snapshot_query_service import (
    AnalysisSnapshotScope,
    ReadModelIntegrityError,
    SnapshotQueryService,
    ValidatedConsolidatedAnalysis,
)
from agent_visibility_analysis.metrics.model import canonical_document_sha256
from agent_visibility_analysis.normalization.model import (
    NormalizationStatus,
    NormalizedProbe,
)
from agent_visibility_analysis.probe_analysis.model import (
    CitationAttributionAnalysis,
    PerceptionAnalysis,
    ProbeAnalysis,
    RankingAnalysis,
    RecommendationAnalysis,
    RecommendationDecision,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


class SnapshotRunNotFoundError(LookupError):
    """A run is not a member of the explicitly requested metric snapshot."""


class AnalysisRunReader(Protocol):
    def find_many_analyses(
        self,
        analysis_ids: list[UUID],
    ) -> dict[UUID, PersistedProbeAnalysis]: ...

    def find_many_normalizations(
        self,
        normalization_ids: list[UUID],
    ) -> dict[UUID, PersistedNormalizationRead]: ...

    def find_many_capture_runs(
        self,
        run_ids: list[UUID],
    ) -> dict[UUID, CaptureRunRead]: ...


@dataclass(frozen=True)
class ValidatedNormalization:
    persisted: PersistedNormalizationRead
    document: NormalizedProbe


@dataclass(frozen=True)
class SnapshotRunContext:
    consolidated: ValidatedConsolidatedAnalysis
    capture: CaptureRunRead
    normalization: ValidatedNormalization | None


@dataclass(frozen=True)
class SnapshotRunSummary:
    run_id: UUID
    consolidated_analysis_id: UUID
    normalization_id: UUID | None
    created_at: datetime
    normalization_status: str
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    query: str
    entity_count: int
    mention_count: int
    recommended_count: int
    ranking_observation_count: int
    citation_support_count: int


@dataclass(frozen=True)
class SnapshotRunPage:
    items: tuple[SnapshotRunSummary, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class ValidatedAtomicAnalyses:
    entity_mention: tuple[PersistedProbeAnalysis, ProbeAnalysis]
    recommendation: tuple[PersistedProbeAnalysis, RecommendationAnalysis]
    perception: tuple[PersistedProbeAnalysis, PerceptionAnalysis]
    ranking: tuple[PersistedProbeAnalysis, RankingAnalysis]
    citation_attribution: tuple[
        PersistedProbeAnalysis,
        CitationAttributionAnalysis,
    ]


@dataclass(frozen=True)
class SnapshotRunDetail:
    snapshot_id: UUID
    context: SnapshotRunContext
    atomic: ValidatedAtomicAnalyses


AtomicAnalysisDocument = (
    ProbeAnalysis
    | RecommendationAnalysis
    | PerceptionAnalysis
    | RankingAnalysis
    | CitationAttributionAnalysis
)


class RunQueryService:
    def __init__(
        self,
        snapshot_query_service: SnapshotQueryService,
        repository: AnalysisRunReader,
    ) -> None:
        self._snapshot_query_service = snapshot_query_service
        self._repository = repository

    def list_runs(
        self,
        snapshot_id: UUID,
        *,
        limit: int,
        cursor: str | None,
        provider: str | None,
        model: str | None,
        normalization_status: NormalizationStatus | None,
        entity_id: UUID | None,
        recommendation_decision: RecommendationDecision | None,
    ) -> SnapshotRunPage:
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        filter_sha256 = self._filter_sha256(
            provider=provider,
            model=model,
            normalization_status=normalization_status,
            entity_id=entity_id,
            recommendation_decision=recommendation_decision,
        )
        decoded = decode_run_cursor(cursor) if cursor is not None else None
        if decoded is not None and (
            decoded.snapshot_id != snapshot_id
            or decoded.filter_sha256 != filter_sha256
        ):
            raise InvalidCursorError(
                "The pagination cursor does not match this run query"
            )
        contexts = self._load_contexts(scope, scope.consolidated)
        filtered = [
            context
            for context in contexts
            if self._matches_filters(
                context,
                provider=provider,
                model=model,
                normalization_status=normalization_status,
                entity_id=entity_id,
                recommendation_decision=recommendation_decision,
            )
        ]
        ordered = sorted(
            filtered,
            key=lambda item: (item.capture.created_at, item.capture.id),
            reverse=True,
        )
        if cursor is not None:
            assert decoded is not None
            ordered = [
                item
                for item in ordered
                if (item.capture.created_at, item.capture.id)
                < (decoded.created_at, decoded.run_id)
            ]
        selected = ordered[:limit]
        next_cursor = None
        if len(ordered) > limit and selected:
            last = selected[-1].capture
            next_cursor = encode_run_cursor(
                RunCursor(
                    snapshot_id=snapshot_id,
                    created_at=last.created_at,
                    run_id=last.id,
                    filter_sha256=filter_sha256,
                )
            )
        return SnapshotRunPage(
            items=tuple(self._summary(context) for context in selected),
            next_cursor=next_cursor,
        )

    def get_run(self, snapshot_id: UUID, run_id: UUID) -> SnapshotRunDetail:
        scope = self._snapshot_query_service.get_scope(snapshot_id)
        selected = [
            item for item in scope.consolidated if item.document.run_id == run_id
        ]
        if not selected:
            raise SnapshotRunNotFoundError(str(run_id))
        if len(selected) != 1:
            raise ReadModelIntegrityError(
                "Snapshot contains duplicate consolidated run membership"
            )
        context = self._load_contexts(scope, tuple(selected))[0]
        atomic = self._load_atomic(context)
        self._validate_consolidated_projection(context, atomic)
        self._validate_evidence_spans(context, atomic)
        return SnapshotRunDetail(
            snapshot_id=snapshot_id,
            context=context,
            atomic=atomic,
        )

    def load_scope_details(
        self,
        scope: AnalysisSnapshotScope,
    ) -> tuple[SnapshotRunDetail, ...]:
        """Load and validate every run with three batch repository reads."""

        contexts = self._load_contexts(scope, scope.consolidated)
        atomic_by_context = self._load_many_atomic(contexts)
        details: list[SnapshotRunDetail] = []
        for context, atomic in zip(contexts, atomic_by_context, strict=True):
            self._validate_consolidated_projection(context, atomic)
            self._validate_evidence_spans(context, atomic)
            details.append(
                SnapshotRunDetail(
                    snapshot_id=scope.snapshot.persisted.id,
                    context=context,
                    atomic=atomic,
                )
            )
        return tuple(details)

    def _load_contexts(
        self,
        scope: AnalysisSnapshotScope,
        consolidated: tuple[ValidatedConsolidatedAnalysis, ...],
    ) -> tuple[SnapshotRunContext, ...]:
        del scope
        run_ids = [item.document.run_id for item in consolidated]
        normalization_ids = [
            item.document.normalization_id
            for item in consolidated
            if item.document.normalization_id is not None
        ]
        try:
            capture_by_id = self._repository.find_many_capture_runs(run_ids)
            normalization_by_id = self._repository.find_many_normalizations(
                normalization_ids
            )
        except ReadRepositoryDataError as exc:
            raise ReadModelIntegrityError(
                "Run scope contains an invalid persisted row"
            ) from exc
        if set(capture_by_id) != set(run_ids):
            raise ReadModelIntegrityError(
                "Snapshot run scope is missing historical Capture evidence"
            )
        if set(normalization_by_id) != set(normalization_ids):
            raise ReadModelIntegrityError(
                "Snapshot run scope is missing an exact normalization"
            )

        result: list[SnapshotRunContext] = []
        for item in consolidated:
            normalization = None
            normalization_id = item.document.normalization_id
            if normalization_id is not None:
                normalization = self._validate_normalization(
                    normalization_by_id[normalization_id],
                    item,
                    capture_by_id[item.document.run_id],
                )
            result.append(
                SnapshotRunContext(
                    consolidated=item,
                    capture=capture_by_id[item.document.run_id],
                    normalization=normalization,
                )
            )
        return tuple(result)

    @staticmethod
    def _validate_normalization(
        persisted: PersistedNormalizationRead,
        consolidated: ValidatedConsolidatedAnalysis,
        capture: CaptureRunRead,
    ) -> ValidatedNormalization:
        try:
            document = NormalizedProbe.model_validate(persisted.document)
        except ValidationError as exc:
            raise ReadModelIntegrityError(
                "Persisted normalization document is invalid"
            ) from exc
        if canonical_document_sha256(document) != persisted.document_sha256:
            raise ReadModelIntegrityError(
                "Normalization document hash does not match storage"
            )
        metadata = (
            persisted.run_id,
            persisted.status,
            persisted.schema_version,
            persisted.normalizer,
            persisted.normalizer_version,
            persisted.input_artifact_id,
            persisted.input_sha256,
        )
        document_metadata = (
            document.run_id,
            document.status.value,
            document.schema_version,
            document.provenance.normalizer,
            document.provenance.normalizer_version,
            document.provenance.response_artifact_id,
            document.provenance.response_sha256,
        )
        if metadata != document_metadata:
            raise ReadModelIntegrityError(
                "Normalization row metadata does not match document"
            )
        if persisted.run_id != consolidated.document.run_id:
            raise ReadModelIntegrityError(
                "Normalization belongs to a different run"
            )
        if document.status is not consolidated.document.normalization_status:
            raise ReadModelIntegrityError(
                "Consolidated and normalization statuses differ"
            )
        capture_target = (
            capture.provider,
            capture.surface,
            capture.requested_model,
        )
        normalized_target = (
            document.target.provider,
            document.target.surface,
            document.target.requested_model,
        )
        if capture_target != normalized_target:
            raise ReadModelIntegrityError(
                "Normalization target differs from historical Capture target"
            )
        if (
            capture.reported_model is not None
            and document.target.reported_model is not None
            and capture.reported_model != document.target.reported_model
        ):
            raise ReadModelIntegrityError(
                "Reported model differs between Capture and normalization"
            )
        return ValidatedNormalization(persisted=persisted, document=document)

    def _load_atomic(
        self,
        context: SnapshotRunContext,
    ) -> ValidatedAtomicAnalyses:
        return self._load_many_atomic((context,))[0]

    def _load_many_atomic(
        self,
        contexts: tuple[SnapshotRunContext, ...],
    ) -> tuple[ValidatedAtomicAnalyses, ...]:
        expected_ids: list[UUID] = []
        for context in contexts:
            sources = context.consolidated.document.sources
            context_ids = [
                sources.entity_mention.analysis_id,
                sources.recommendation.analysis_id,
                sources.perception.analysis_id,
                sources.ranking.analysis_id,
                sources.citation_attribution.analysis_id,
            ]
            if len(set(context_ids)) != len(context_ids):
                raise ReadModelIntegrityError(
                    "Consolidated sources contain duplicate atomic analysis IDs"
                )
            expected_ids.extend(context_ids)
        unique_ids = list(dict.fromkeys(expected_ids))
        try:
            persisted_by_id = self._repository.find_many_analyses(unique_ids)
        except ReadRepositoryDataError as exc:
            raise ReadModelIntegrityError(
                "Atomic analysis storage row is invalid"
            ) from exc
        if set(persisted_by_id) != set(unique_ids):
            raise ReadModelIntegrityError(
                "Consolidated source is missing an exact atomic analysis"
            )
        return tuple(
            self._atomic_from_rows(context, persisted_by_id)
            for context in contexts
        )

    def _atomic_from_rows(
        self,
        context: SnapshotRunContext,
        persisted_by_id: dict[UUID, PersistedProbeAnalysis],
    ) -> ValidatedAtomicAnalyses:
        sources = context.consolidated.document.sources
        mention = cast(
            ProbeAnalysis,
            self._validate_atomic(
                persisted_by_id[sources.entity_mention.analysis_id],
                sources.entity_mention.document_sha256,
                "entity_mention",
                ProbeAnalysis,
                context,
            ),
        )
        recommendation = cast(
            RecommendationAnalysis,
            self._validate_atomic(
                persisted_by_id[sources.recommendation.analysis_id],
                sources.recommendation.document_sha256,
                "recommendation",
                RecommendationAnalysis,
                context,
            ),
        )
        perception = cast(
            PerceptionAnalysis,
            self._validate_atomic(
                persisted_by_id[sources.perception.analysis_id],
                sources.perception.document_sha256,
                "perception",
                PerceptionAnalysis,
                context,
            ),
        )
        ranking = cast(
            RankingAnalysis,
            self._validate_atomic(
                persisted_by_id[sources.ranking.analysis_id],
                sources.ranking.document_sha256,
                "ranking",
                RankingAnalysis,
                context,
            ),
        )
        citation = cast(
            CitationAttributionAnalysis,
            self._validate_atomic(
                persisted_by_id[sources.citation_attribution.analysis_id],
                sources.citation_attribution.document_sha256,
                "citation_attribution",
                CitationAttributionAnalysis,
                context,
            ),
        )
        return ValidatedAtomicAnalyses(
            entity_mention=(
                persisted_by_id[sources.entity_mention.analysis_id],
                mention,
            ),
            recommendation=(
                persisted_by_id[sources.recommendation.analysis_id],
                recommendation,
            ),
            perception=(
                persisted_by_id[sources.perception.analysis_id],
                perception,
            ),
            ranking=(
                persisted_by_id[sources.ranking.analysis_id],
                ranking,
            ),
            citation_attribution=(
                persisted_by_id[sources.citation_attribution.analysis_id],
                citation,
            ),
        )

    @staticmethod
    def _validate_atomic(
        persisted: PersistedProbeAnalysis,
        referenced_sha256: str,
        expected_type: str,
        model_type: type[BaseModel],
        context: SnapshotRunContext,
    ) -> BaseModel:
        if persisted.analysis_type != expected_type:
            raise ReadModelIntegrityError(
                "Atomic source analysis_type differs from its reference"
            )
        if persisted.document_sha256 != referenced_sha256:
            raise ReadModelIntegrityError(
                "Atomic source hash differs from its reference"
            )
        try:
            document = cast(
                AtomicAnalysisDocument,
                model_type.model_validate(persisted.document),
            )
        except ValidationError as exc:
            raise ReadModelIntegrityError(
                "Persisted atomic analysis document is invalid"
            ) from exc
        if canonical_document_sha256(document) != persisted.document_sha256:
            raise ReadModelIntegrityError(
                "Atomic analysis document hash does not match storage"
            )
        common_metadata = (
            persisted.run_id,
            persisted.normalization_id,
            persisted.schema_version,
            persisted.normalization_status,
            persisted.analyzer,
            persisted.analyzer_version,
            persisted.judge,
            persisted.judge_version,
            persisted.provider,
            persisted.requested_model,
            persisted.reported_model,
            persisted.prompt_version,
        )
        document_metadata = (
            document.run_id,
            document.normalization_id,
            document.schema_version,
            document.normalization_status.value,
            document.analyzer,
            document.analyzer_version,
            getattr(document, "judge", None),
            getattr(document, "judge_version", None),
            getattr(document, "provider", None),
            getattr(document, "requested_model", None),
            getattr(document, "reported_model", None),
            getattr(document, "prompt_version", None),
        )
        if common_metadata != document_metadata:
            raise ReadModelIntegrityError(
                "Atomic analysis row metadata does not match document"
            )
        consolidated = context.consolidated.document
        if document.run_id != consolidated.run_id:
            raise ReadModelIntegrityError("Atomic analysis belongs to another run")
        if document.normalization_id != consolidated.normalization_id:
            raise ReadModelIntegrityError(
                "Atomic analysis belongs to another normalization"
            )
        if (
            document.normalization_status is not consolidated.normalization_status
        ):
            raise ReadModelIntegrityError(
                "Atomic analysis normalization status differs"
            )
        return document

    @staticmethod
    def _validate_consolidated_projection(
        context: SnapshotRunContext,
        atomic: ValidatedAtomicAnalyses,
    ) -> None:
        consolidated = context.consolidated.document
        mention = atomic.entity_mention[1]
        recommendation = atomic.recommendation[1]
        perception = atomic.perception[1]
        ranking = atomic.ranking[1]
        citation = atomic.citation_attribution[1]
        if mention.entities != [entity.mention for entity in consolidated.entities]:
            raise ReadModelIntegrityError(
                "Consolidated mentions differ from their atomic source"
            )
        if recommendation.entities != [
            entity.recommendation for entity in consolidated.entities
        ]:
            raise ReadModelIntegrityError(
                "Consolidated recommendations differ from their atomic source"
            )
        if perception.entities != [
            entity.perception for entity in consolidated.entities
        ]:
            raise ReadModelIntegrityError(
                "Consolidated perceptions differ from their atomic source"
            )
        if ranking.entities != [entity.ranking for entity in consolidated.entities]:
            raise ReadModelIntegrityError(
                "Consolidated rankings differ from their atomic source"
            )
        if ranking.relations != consolidated.ranking_relations:
            raise ReadModelIntegrityError(
                "Consolidated ranking relations differ from atomic source"
            )
        if citation.citations != consolidated.citations:
            raise ReadModelIntegrityError(
                "Consolidated citations differ from atomic source"
            )
        if citation.supports != consolidated.citation_supports:
            raise ReadModelIntegrityError(
                "Consolidated citation supports differ from atomic source"
            )

    @classmethod
    def _validate_evidence_spans(
        cls,
        context: SnapshotRunContext,
        atomic: ValidatedAtomicAnalyses,
    ) -> None:
        response_text = (
            context.normalization.document.response.text
            if context.normalization is not None
            and context.normalization.document.response is not None
            else None
        )
        if context.normalization is not None:
            for normalized_support in (
                context.normalization.document.citation_supports
            ):
                span = (
                    normalized_support.start_index,
                    normalized_support.end_index,
                    normalized_support.text,
                )
                if span == (None, None, None):
                    continue
                if any(value is None for value in span):
                    raise ReadModelIntegrityError(
                        "Normalized citation support has an incomplete span"
                    )
                assert normalized_support.start_index is not None
                assert normalized_support.end_index is not None
                assert normalized_support.text is not None
                cls._validate_span(
                    response_text,
                    normalized_support.start_index,
                    normalized_support.end_index,
                    normalized_support.text,
                )
        for mentioned_entity in atomic.entity_mention[1].entities:
            for mention_evidence in mentioned_entity.mentions:
                cls._validate_span(
                    response_text,
                    mention_evidence.start,
                    mention_evidence.end,
                    mention_evidence.text,
                )
        for recommended_entity in atomic.recommendation[1].entities:
            for recommendation_evidence in recommended_entity.evidence:
                cls._validate_span(
                    response_text,
                    recommendation_evidence.start,
                    recommendation_evidence.end,
                    recommendation_evidence.text,
                )
        for perceived_entity in atomic.perception[1].entities:
            for perception_evidence in perceived_entity.perceptions:
                cls._validate_span(
                    response_text,
                    perception_evidence.start,
                    perception_evidence.end,
                    perception_evidence.text,
                )
        ranking = atomic.ranking[1]
        for ranked_entity in ranking.entities:
            for ranking_evidence in ranked_entity.evidence:
                cls._validate_span(
                    response_text,
                    ranking_evidence.start,
                    ranking_evidence.end,
                    ranking_evidence.text,
                )
        for relation in ranking.relations:
            for relation_evidence in relation.evidence:
                cls._validate_span(
                    response_text,
                    relation_evidence.start,
                    relation_evidence.end,
                    relation_evidence.text,
                )
        for attributed_support in atomic.citation_attribution[1].supports:
            span = (
                attributed_support.start,
                attributed_support.end,
                attributed_support.text,
            )
            if span == (None, None, None):
                continue
            if any(value is None for value in span):
                raise ReadModelIntegrityError(
                    "Citation support contains an incomplete evidence span"
                )
            assert attributed_support.start is not None
            assert attributed_support.end is not None
            assert attributed_support.text is not None
            cls._validate_span(
                response_text,
                attributed_support.start,
                attributed_support.end,
                attributed_support.text,
            )

    @staticmethod
    def _validate_span(
        response_text: str | None,
        start: int,
        end: int,
        text: str,
    ) -> None:
        if response_text is None:
            raise ReadModelIntegrityError(
                "Evidence span exists without normalized response text"
            )
        if end < start or end > len(response_text):
            raise ReadModelIntegrityError("Evidence span is outside response text")
        if response_text[start:end] != text:
            raise ReadModelIntegrityError(
                "Evidence span does not match normalized response text"
            )

    @staticmethod
    def _matches_filters(
        context: SnapshotRunContext,
        *,
        provider: str | None,
        model: str | None,
        normalization_status: NormalizationStatus | None,
        entity_id: UUID | None,
        recommendation_decision: RecommendationDecision | None,
    ) -> bool:
        document = context.consolidated.document
        target_provider = (
            context.normalization.document.target.provider
            if context.normalization is not None
            else context.capture.provider
        )
        target_model = (
            context.normalization.document.target.requested_model
            if context.normalization is not None
            else context.capture.requested_model
        )
        if provider is not None and target_provider != provider:
            return False
        if model is not None and target_model != model:
            return False
        if (
            normalization_status is not None
            and document.normalization_status is not normalization_status
        ):
            return False
        if entity_id is not None and all(
            entity.entity_id != entity_id for entity in document.entities
        ):
            return False
        return recommendation_decision is None or any(
            entity.recommendation.decision is recommendation_decision
            for entity in document.entities
        )

    @staticmethod
    def _summary(context: SnapshotRunContext) -> SnapshotRunSummary:
        document = context.consolidated.document
        normalization = context.normalization
        provider = (
            normalization.document.target.provider
            if normalization is not None
            else context.capture.provider
        )
        surface = (
            normalization.document.target.surface
            if normalization is not None
            else context.capture.surface
        )
        requested_model = (
            normalization.document.target.requested_model
            if normalization is not None
            else context.capture.requested_model
        )
        reported_model = (
            normalization.document.target.reported_model
            if normalization is not None
            else context.capture.reported_model
        )
        return SnapshotRunSummary(
            run_id=document.run_id,
            consolidated_analysis_id=context.consolidated.persisted.id,
            normalization_id=document.normalization_id,
            created_at=context.capture.created_at,
            normalization_status=document.normalization_status.value,
            provider=provider,
            surface=surface,
            requested_model=requested_model,
            reported_model=reported_model,
            query=context.capture.query,
            entity_count=len(document.entities),
            mention_count=sum(
                len(entity.mention.mentions) for entity in document.entities
            ),
            recommended_count=sum(
                entity.recommendation.decision
                is RecommendationDecision.RECOMMENDED
                for entity in document.entities
            ),
            ranking_observation_count=(
                sum(
                    entity.ranking.position is not None
                    for entity in document.entities
                )
                + len(document.ranking_relations)
            ),
            citation_support_count=len(document.citation_supports),
        )

    @staticmethod
    def _filter_sha256(
        *,
        provider: str | None,
        model: str | None,
        normalization_status: NormalizationStatus | None,
        entity_id: UUID | None,
        recommendation_decision: RecommendationDecision | None,
    ) -> str:
        payload = {
            "provider": provider,
            "model": model,
            "normalization_status": (
                normalization_status.value
                if normalization_status is not None
                else None
            ),
            "entity_id": str(entity_id) if entity_id is not None else None,
            "recommendation_decision": (
                recommendation_decision.value
                if recommendation_decision is not None
                else None
            ),
        }
        return sha256(
            orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()


__all__ = [
    "RunQueryService",
    "SnapshotRunDetail",
    "SnapshotRunNotFoundError",
    "SnapshotRunPage",
    "SnapshotRunSummary",
    "ValidatedAtomicAnalyses",
    "ValidatedNormalization",
]

