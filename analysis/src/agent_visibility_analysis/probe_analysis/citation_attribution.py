from __future__ import annotations

from uuid import UUID

from agent_visibility_analysis.normalization.model import (
    NormalizedCitationSupport,
    NormalizedProbe,
)
from agent_visibility_analysis.probe_analysis.literal_evidence import (
    LiteralEvidenceError,
    locate_unique_literal,
)
from agent_visibility_analysis.probe_analysis.model import (
    CitationAttributionAnalysis,
    CitationSourceObservation,
    CitationSupportAttribution,
    CitationSupportLocalizationStatus,
    EntityMentionAnalysis,
)


class InvalidCitationAttribution(ValueError):
    """Raised when normalized citation evidence is structurally contradictory."""


class CitationAttributionAnalyzer:
    """Attribute normalized citation supports to directly overlapping mentions."""

    NAME = "citation-attribution"
    VERSION = "1.0.0"

    def analyze(
        self,
        normalized: NormalizedProbe,
        mentions: EntityMentionAnalysis,
        *,
        normalization_id: UUID | None = None,
    ) -> CitationAttributionAnalysis:
        citations, source_indices = self._copy_and_validate_citations(
            normalized
        )
        response_text = (
            normalized.response.text
            if normalized.response is not None and mentions.text_available
            else None
        )
        supports = [
            self._attribute_support(
                support_index=index,
                support=support,
                source_indices=source_indices,
                response_text=response_text,
                mentions=mentions,
            )
            for index, support in enumerate(normalized.citation_supports)
        ]

        return CitationAttributionAnalysis(
            run_id=normalized.run_id,
            normalization_id=normalization_id,
            schema_version=normalized.schema_version,
            normalization_status=normalized.status,
            language=mentions.language,
            text_available=response_text is not None,
            analyzer=self.NAME,
            analyzer_version=self.VERSION,
            citations=citations,
            supports=supports,
        )

    @staticmethod
    def _copy_and_validate_citations(
        normalized: NormalizedProbe,
    ) -> tuple[list[CitationSourceObservation], set[int]]:
        citations: list[CitationSourceObservation] = []
        source_indices: set[int] = set()
        for citation in normalized.citations:
            if citation.source_index < 0:
                raise InvalidCitationAttribution(
                    "Citation source_index must not be negative"
                )
            if citation.source_index in source_indices:
                raise InvalidCitationAttribution(
                    "Citation source_index must be unique"
                )
            source_indices.add(citation.source_index)
            citations.append(
                CitationSourceObservation.model_validate(
                    citation.model_dump()
                )
            )
        return citations, source_indices

    @classmethod
    def _attribute_support(
        cls,
        *,
        support_index: int,
        support: NormalizedCitationSupport,
        source_indices: set[int],
        response_text: str | None,
        mentions: EntityMentionAnalysis,
    ) -> CitationSupportAttribution:
        if not support.source_indices:
            raise InvalidCitationAttribution(
                f"Citation support {support_index} must contain source_indices"
            )

        unknown_indices = set(support.source_indices) - source_indices
        if unknown_indices:
            raise InvalidCitationAttribution(
                f"Citation support {support_index} references unknown source_index"
            )

        status, start, end, text = cls._resolve_support(
            support,
            response_text,
        )
        entity_ids = (
            cls._overlapping_entity_ids(start, end, mentions)
            if start is not None and end is not None
            else []
        )
        return CitationSupportAttribution(
            support_index=support_index,
            source_indices=list(support.source_indices),
            localization_status=status,
            start=start,
            end=end,
            text=text,
            entity_ids=entity_ids,
        )

    @staticmethod
    def _resolve_support(
        support: NormalizedCitationSupport,
        response_text: str | None,
    ) -> tuple[
        CitationSupportLocalizationStatus,
        int | None,
        int | None,
        str | None,
    ]:
        if response_text is None:
            return (
                CitationSupportLocalizationStatus.UNLOCATABLE,
                None,
                None,
                support.text,
            )

        has_complete_span = (
            support.start_index is not None and support.end_index is not None
        )
        if has_complete_span:
            start = support.start_index
            end = support.end_index
            assert start is not None
            assert end is not None
            if start < 0 or start >= end or end > len(response_text):
                raise InvalidCitationAttribution(
                    "Citation support span is outside response text"
                )
            resolved_text = response_text[start:end]
            if support.text is not None and resolved_text != support.text:
                raise InvalidCitationAttribution(
                    "Citation support text does not match its span"
                )
            return (
                CitationSupportLocalizationStatus.PROVIDED_SPAN,
                start,
                end,
                resolved_text,
            )

        if support.text is not None and support.text.strip():
            try:
                start, end = locate_unique_literal(
                    response_text,
                    support.text,
                )
            except LiteralEvidenceError:
                return (
                    CitationSupportLocalizationStatus.UNLOCATABLE,
                    None,
                    None,
                    support.text,
                )
            return (
                CitationSupportLocalizationStatus.LOCATED_FROM_TEXT,
                start,
                end,
                support.text,
            )

        return (
            CitationSupportLocalizationStatus.UNLOCATABLE,
            None,
            None,
            support.text,
        )

    @staticmethod
    def _overlapping_entity_ids(
        support_start: int,
        support_end: int,
        mentions: EntityMentionAnalysis,
    ) -> list[UUID]:
        entity_ids: list[UUID] = []
        for entity in mentions.entities:
            if not entity.mentioned:
                continue
            overlaps = any(
                mention.start < support_end
                and support_start < mention.end
                for mention in entity.mentions
            )
            if overlaps and entity.entity_id not in entity_ids:
                entity_ids.append(entity.entity_id)
        return entity_ids
