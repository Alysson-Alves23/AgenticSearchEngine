from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar, cast
from uuid import UUID

from pydantic import BaseModel, ValidationError

from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationAttributionAnalysis,
    ConsolidatedEntityObservation,
    ConsolidatedProbeAnalysis,
    ConsolidatedProbeSelection,
    ConsolidatedProbeSources,
    PerceptionAnalysis,
    ProbeAnalysis,
    RankingAnalysis,
    RecommendationAnalysis,
)
from agent_visibility_analysis.probe_analysis.repository import (
    AnalysisDocument,
    PersistedProbeAnalysis,
)


class ConsolidatedProbeError(ValueError):
    """Base error for an invalid or incomplete consolidated composition."""


class ConsolidatedProbeSourceNotFound(ConsolidatedProbeError):
    """A selected atomic analysis ID does not exist."""


class ConsolidatedProbeSourceInvalid(ConsolidatedProbeError):
    """A selected row cannot be validated as its expected atomic document."""


class ConsolidatedProbeIntegrityError(ConsolidatedProbeError):
    """Selected atomic documents are not one compatible analytical bundle."""


class AnalysisDocumentStore(Protocol):
    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None:
        """Load one exact persisted analysis document."""

    def save(self, analysis_type: str, analysis: AnalysisDocument) -> UUID:
        """Persist one append-only analysis document."""


@dataclass(frozen=True)
class _LoadedSources:
    entity_mention: tuple[AnalysisComponentReference, ProbeAnalysis]
    recommendation: tuple[AnalysisComponentReference, RecommendationAnalysis]
    perception: tuple[AnalysisComponentReference, PerceptionAnalysis]
    ranking: tuple[AnalysisComponentReference, RankingAnalysis]
    citation_attribution: tuple[
        AnalysisComponentReference,
        CitationAttributionAnalysis,
    ]


DocumentModel = TypeVar("DocumentModel", bound=BaseModel)


class _AnalysisMetadata(Protocol):
    run_id: UUID
    normalization_id: UUID | None
    schema_version: str
    normalization_status: NormalizationStatus
    language: str
    text_available: bool


class _EntityWithId(Protocol):
    entity_id: UUID


EntityModel = TypeVar("EntityModel", bound=BaseModel)


class ConsolidatedProbeAssembler:
    """Pure, deterministic composition of five validated atomic documents."""

    NAME = "consolidated-probe"
    VERSION = "1.0.0"

    def assemble(
        self,
        sources: _LoadedSources,
    ) -> ConsolidatedProbeAnalysis:
        entity_mention = sources.entity_mention[1]
        recommendation = sources.recommendation[1]
        perception = sources.perception[1]
        ranking = sources.ranking[1]
        citation_attribution = sources.citation_attribution[1]
        self._validate_cross_document_integrity(
            (
                ("entity_mention", entity_mention),
                ("recommendation", recommendation),
                ("perception", perception),
                ("ranking", ranking),
                ("citation_attribution", citation_attribution),
            )
        )

        mention_by_id = self._index_entities(
            entity_mention.entities,
            "entity_mention",
        )
        expected_ids = set(mention_by_id)
        recommendation_by_id = self._index_exact_entities(
            recommendation.entities,
            expected_ids,
            "recommendation",
        )
        perception_by_id = self._index_exact_entities(
            perception.entities,
            expected_ids,
            "perception",
        )
        ranking_by_id = self._index_exact_entities(
            ranking.entities,
            expected_ids,
            "ranking",
        )
        self._validate_citation_entity_ids(
            citation_attribution,
            expected_ids,
        )

        citation_support_indices: dict[UUID, list[int]] = {
            entity_id: [] for entity_id in expected_ids
        }
        for support in citation_attribution.supports:
            for entity_id in support.entity_ids:
                citation_support_indices[entity_id].append(support.support_index)

        entities = [
            ConsolidatedEntityObservation(
                entity_id=entity_id,
                mention=mention,
                recommendation=recommendation_by_id[entity_id],
                perception=perception_by_id[entity_id],
                ranking=ranking_by_id[entity_id],
                citation_support_indices=citation_support_indices[entity_id],
            )
            for entity_id, mention in mention_by_id.items()
        ]

        mention_document = entity_mention
        return ConsolidatedProbeAnalysis(
            run_id=mention_document.run_id,
            normalization_id=mention_document.normalization_id,
            context_id=mention_document.context_id,
            context_sha256=mention_document.context_sha256,
            schema_version=mention_document.schema_version,
            normalization_status=mention_document.normalization_status,
            language=mention_document.language,
            text_available=mention_document.text_available,
            analyzer=self.NAME,
            analyzer_version=self.VERSION,
            sources=ConsolidatedProbeSources(
                entity_mention=sources.entity_mention[0],
                recommendation=sources.recommendation[0],
                perception=sources.perception[0],
                ranking=sources.ranking[0],
                citation_attribution=sources.citation_attribution[0],
            ),
            entities=entities,
            ranking_relations=[
                relation.model_copy(deep=True) for relation in ranking.relations
            ],
            citations=[
                citation.model_copy(deep=True)
                for citation in citation_attribution.citations
            ],
            citation_supports=[
                support.model_copy(deep=True)
                for support in citation_attribution.supports
            ],
        )

    @staticmethod
    def _validate_cross_document_integrity(
        documents: Sequence[tuple[str, _AnalysisMetadata]],
    ) -> None:
        first_name, first = documents[0]
        fields = (
            "run_id",
            "normalization_id",
            "context_id",
            "context_sha256",
            "schema_version",
            "normalization_status",
            "language",
            "text_available",
        )
        for name, document in documents:
            for field in fields:
                expected = getattr(first, field)
                actual = getattr(document, field)
                if actual != expected:
                    raise ConsolidatedProbeIntegrityError(
                        "Incompatible consolidated source documents: "
                        f"{name}.{field} differs from "
                        f"{first_name}.{field}"
                    )

    @staticmethod
    def _index_entities(
        entities: Sequence[EntityModel],
        source_name: str,
    ) -> dict[UUID, EntityModel]:
        indexed: dict[UUID, EntityModel] = {}
        for entity in entities:
            entity_id = cast(_EntityWithId, entity).entity_id
            if entity_id in indexed:
                raise ConsolidatedProbeIntegrityError(
                    f"{source_name} contains duplicate entity_id {entity_id}"
                )
            indexed[entity_id] = entity
        return indexed

    @classmethod
    def _index_exact_entities(
        cls,
        entities: Sequence[EntityModel],
        expected_ids: set[UUID],
        source_name: str,
    ) -> dict[UUID, EntityModel]:
        indexed = cls._index_entities(entities, source_name)
        actual_ids = set(indexed)
        missing = expected_ids - actual_ids
        unknown = actual_ids - expected_ids
        if missing or unknown:
            details: list[str] = []
            if missing:
                details.append(f"missing={sorted(str(value) for value in missing)}")
            if unknown:
                details.append(f"unknown={sorted(str(value) for value in unknown)}")
            raise ConsolidatedProbeIntegrityError(
                f"{source_name} entity IDs do not match entity_mention: "
                + ", ".join(details)
            )
        return indexed

    @staticmethod
    def _validate_citation_entity_ids(
        citation_analysis: CitationAttributionAnalysis,
        expected_ids: set[UUID],
    ) -> None:
        for support in citation_analysis.supports:
            unknown = set(support.entity_ids) - expected_ids
            if unknown:
                raise ConsolidatedProbeIntegrityError(
                    "citation_attribution contains unknown entity IDs: "
                    + ", ".join(sorted(str(value) for value in unknown))
                )


class ConsolidatedProbeService:
    """Loads an explicit selection and builds its consolidated document."""

    _SOURCE_SPECS = (
        (
            "entity_mention_analysis_id",
            "entity_mention",
            ProbeAnalysis,
            "entity_mention",
        ),
        (
            "recommendation_analysis_id",
            "recommendation",
            RecommendationAnalysis,
            "recommendation",
        ),
        (
            "perception_analysis_id",
            "perception",
            PerceptionAnalysis,
            "perception",
        ),
        ("ranking_analysis_id", "ranking", RankingAnalysis, "ranking"),
        (
            "citation_attribution_analysis_id",
            "citation_attribution",
            CitationAttributionAnalysis,
            "citation_attribution",
        ),
    )

    def __init__(
        self,
        repository: AnalysisDocumentStore,
        assembler: ConsolidatedProbeAssembler | None = None,
    ) -> None:
        self._repository = repository
        self._assembler = assembler or ConsolidatedProbeAssembler()

    def consolidate(
        self,
        selection: ConsolidatedProbeSelection,
    ) -> ConsolidatedProbeAnalysis:
        loaded: dict[str, tuple[AnalysisComponentReference, BaseModel]] = {}
        for (
            selection_field,
            source_name,
            model_type,
            expected_type,
        ) in self._SOURCE_SPECS:
            analysis_id = getattr(selection, selection_field)
            loaded[source_name] = self._load_source(
                analysis_id=analysis_id,
                source_name=source_name,
                expected_type=expected_type,
                model_type=model_type,
            )

        return self._assembler.assemble(
            _LoadedSources(
                entity_mention=self._typed_source(
                    loaded["entity_mention"], ProbeAnalysis
                ),
                recommendation=self._typed_source(
                    loaded["recommendation"], RecommendationAnalysis
                ),
                perception=self._typed_source(loaded["perception"], PerceptionAnalysis),
                ranking=self._typed_source(loaded["ranking"], RankingAnalysis),
                citation_attribution=self._typed_source(
                    loaded["citation_attribution"], CitationAttributionAnalysis
                ),
            )
        )

    def consolidate_and_persist(
        self,
        selection: ConsolidatedProbeSelection,
    ) -> UUID:
        analysis = self.consolidate(selection)
        return self._repository.save(
            ConsolidatedProbeAnalysis.ANALYSIS_TYPE,
            analysis,
        )

    def _load_source(
        self,
        *,
        analysis_id: UUID,
        source_name: str,
        expected_type: str,
        model_type: type[DocumentModel],
    ) -> tuple[AnalysisComponentReference, DocumentModel]:
        persisted = self._repository.find(analysis_id)
        if persisted is None:
            raise ConsolidatedProbeSourceNotFound(
                f"Selected {source_name} analysis does not exist: {analysis_id}"
            )
        if persisted.analysis_type != expected_type:
            raise ConsolidatedProbeSourceInvalid(
                f"Selected {source_name} analysis {analysis_id} has type "
                f"{persisted.analysis_type!r}, expected {expected_type!r}"
            )
        try:
            document = model_type.model_validate(persisted.document)
        except ValidationError as exc:
            raise ConsolidatedProbeSourceInvalid(
                f"Selected {source_name} analysis {analysis_id} is invalid"
            ) from exc
        document_type = getattr(document, "ANALYSIS_TYPE", None)
        if document_type != expected_type:
            raise ConsolidatedProbeSourceInvalid(
                f"Selected {source_name} document declares type "
                f"{document_type!r}, expected {expected_type!r}"
            )
        return (
            AnalysisComponentReference(
                analysis_id=persisted.id,
                analysis_type=persisted.analysis_type,
                document_sha256=persisted.document_sha256,
            ),
            document,
        )

    @staticmethod
    def _typed_source(
        source: tuple[AnalysisComponentReference, BaseModel],
        model_type: type[DocumentModel],
    ) -> tuple[AnalysisComponentReference, DocumentModel]:
        reference, document = source
        if not isinstance(document, model_type):
            raise ConsolidatedProbeSourceInvalid(
                "Internal consolidated source type mismatch"
            )
        return reference, document


__all__ = [
    "AnalysisDocumentStore",
    "ConsolidatedProbeAssembler",
    "ConsolidatedProbeError",
    "ConsolidatedProbeIntegrityError",
    "ConsolidatedProbeService",
    "ConsolidatedProbeSourceInvalid",
    "ConsolidatedProbeSourceNotFound",
]
