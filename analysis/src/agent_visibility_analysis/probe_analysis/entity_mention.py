from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    EntityMention,
    MentionSpan,
    ProbeAnalysis,
)


@dataclass(frozen=True)
class _NormalizedText:
    value: str
    original_starts: tuple[int, ...]
    original_ends: tuple[int, ...]


class EntityMentionAnalyzer:
    NAME = "entity-mention"
    VERSION = "1.1.0"
    SCHEMA_VERSION = "1.0"

    def analyze(
        self,
        normalized: NormalizedProbe,
        context: AnalysisContext,
        *,
        normalization_id: UUID | None = None,
    ) -> ProbeAnalysis:
        text = (
            normalized.response.text
            if normalized.response is not None and normalized.response.text
            else None
        )
        normalized_text = self._normalize_text(text) if text is not None else None

        entities = [
            self._observe_entity(entity, text, normalized_text)
            for entity in context.entities
        ]
        return ProbeAnalysis(
            schema_version=self.SCHEMA_VERSION,
            run_id=normalized.run_id,
            normalization_id=normalization_id,
            context_id=context.context_id,
            context_sha256=context.context_sha256,
            normalization_status=normalized.status,
            language=context.language,
            text_available=text is not None,
            analyzer=self.NAME,
            analyzer_version=self.VERSION,
            entities=entities,
        )

    @classmethod
    def _observe_entity(
        cls,
        entity: EntityDefinition,
        text: str | None,
        normalized_text: _NormalizedText | None,
    ) -> EntityMention:
        if text is None or normalized_text is None:
            return EntityMention(
                entity_id=entity.entity_id,
                canonical_name=entity.canonical_name,
                mentioned=False,
                mentions=[],
            )

        candidates: set[tuple[int, int]] = set()
        for alias in cls._candidate_aliases(entity):
            normalized_alias = cls._normalize_text(alias).value
            if not normalized_alias:
                continue
            candidates.update(
                cls._find_alias_spans(normalized_text.value, normalized_alias)
            )

        spans = cls._select_non_overlapping_spans(
            sorted(candidates, key=lambda span: (span[0], -(span[1] - span[0])))
        )
        mentions = [
            MentionSpan(
                start=normalized_text.original_starts[start],
                end=normalized_text.original_ends[end - 1],
                text=text[
                    normalized_text.original_starts[
                        start
                    ] : normalized_text.original_ends[end - 1]
                ],
            )
            for start, end in spans
        ]
        return EntityMention(
            entity_id=entity.entity_id,
            canonical_name=entity.canonical_name,
            mentioned=bool(mentions),
            mentions=mentions,
        )

    @staticmethod
    def _candidate_aliases(entity: EntityDefinition) -> tuple[str, ...]:
        aliases: list[str] = []
        seen: set[str] = set()
        for alias in (entity.canonical_name, *entity.aliases):
            normalized = EntityMentionAnalyzer._normalize_text(alias).value
            if normalized and normalized not in seen:
                seen.add(normalized)
                aliases.append(alias)
        return tuple(aliases)

    @staticmethod
    def _normalize_text(text: str) -> _NormalizedText:
        normalized_chars: list[str] = []
        original_starts: list[int] = []
        original_ends: list[int] = []
        for start, end in EntityMentionAnalyzer._unicode_clusters(text):
            cluster = text[start:end]
            normalized_cluster = unicodedata.normalize(
                "NFKC",
                unicodedata.normalize("NFKC", cluster).casefold(),
            )
            normalized_chars.extend(normalized_cluster)
            original_starts.extend([start] * len(normalized_cluster))
            original_ends.extend([end] * len(normalized_cluster))
        return _NormalizedText(
            value="".join(normalized_chars),
            original_starts=tuple(original_starts),
            original_ends=tuple(original_ends),
        )

    @staticmethod
    def _unicode_clusters(text: str) -> tuple[tuple[int, int], ...]:
        """Group combining marks with their base for reversible offsets."""
        if not text:
            return ()
        clusters: list[tuple[int, int]] = []
        start = 0
        for index, character in enumerate(text[1:], start=1):
            if not unicodedata.category(character).startswith("M"):
                clusters.append((start, index))
                start = index
        clusters.append((start, len(text)))
        return tuple(clusters)

    @classmethod
    def _find_alias_spans(
        cls,
        text: str,
        alias: str,
    ) -> set[tuple[int, int]]:
        spans: set[tuple[int, int]] = set()
        start = text.find(alias)
        while start >= 0:
            end = start + len(alias)
            if cls._has_boundaries(text, start, end):
                spans.add((start, end))
            start = text.find(alias, start + 1)
        return spans

    @staticmethod
    def _has_boundaries(text: str, start: int, end: int) -> bool:
        before = text[start - 1] if start else None
        after = text[end] if end < len(text) else None
        return not EntityMentionAnalyzer._is_word_character(
            before
        ) and not EntityMentionAnalyzer._is_word_character(after)

    @staticmethod
    def _is_word_character(character: str | None) -> bool:
        return character is not None and (character == "_" or character.isalnum())

    @staticmethod
    def _select_non_overlapping_spans(
        candidates: list[tuple[int, int]],
    ) -> tuple[tuple[int, int], ...]:
        selected: list[tuple[int, int]] = []
        for candidate in candidates:
            if any(
                candidate[0] < existing[1] and existing[0] < candidate[1]
                for existing in selected
            ):
                continue
            selected.append(candidate)
        return tuple(selected)
