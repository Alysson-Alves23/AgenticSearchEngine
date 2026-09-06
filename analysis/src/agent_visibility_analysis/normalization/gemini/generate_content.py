from __future__ import annotations

from typing import Any

from agent_visibility_analysis.normalization.model import (
    NormalizedCitation,
    NormalizedCitationSupport,
    NormalizedResponse,
    NormalizedSearch,
    ProviderNormalizationResult,
)


class GeminiGenerateContentNormalizer:
    """
    Normaliza o payload bruto retornado por:

        gemini / generate-content

    Não acessa banco.
    Não chama Gemini.
    Não executa análise semântica.
    """

    NAME = "gemini-generate-content"
    VERSION = "1.0.0"

    def normalize_response(
        self,
        payload: dict[str, Any],
    ) -> ProviderNormalizationResult:
        if self._is_blocked_prompt(payload):
            return ProviderNormalizationResult(
                response=None,
                search=NormalizedSearch(observed=False),
                reported_model=self._optional_string(
                    payload.get("modelVersion")
                ),
            )

        candidate = self._first_candidate(payload)

        response = NormalizedResponse(
            text=self._extract_text(candidate),
        )

        citations = self._extract_citations(candidate)
        citation_supports = self._extract_citation_supports(candidate)

        search = NormalizedSearch(
            observed=self._search_was_observed(candidate),
            queries=self._extract_search_queries(candidate),
        )

        reported_model = self._optional_string(
            payload.get("modelVersion")
        )

        return ProviderNormalizationResult(
            response=response,
            citations=citations,
            citation_supports=citation_supports,
            search=search,
            reported_model=reported_model,
        )

    @staticmethod
    def _is_blocked_prompt(payload: dict[str, Any]) -> bool:
        candidates = payload.get("candidates")
        feedback = payload.get("promptFeedback")
        return (
            isinstance(candidates, list)
            and not candidates
            and isinstance(feedback, dict)
            and isinstance(feedback.get("blockReason"), str)
            and bool(feedback["blockReason"].strip())
        )

    def _first_candidate(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        candidates = payload.get("candidates")

        if not isinstance(candidates, list) or not candidates:
            raise ValueError("Gemini response has no candidates")

        if len(candidates) != 1:
            raise ValueError("Gemini response must contain exactly one candidate")

        candidate = candidates[0]

        if not isinstance(candidate, dict):
            raise ValueError("Gemini candidate is not an object")  # noqa: TRY004

        return candidate

    def _extract_text(
        self,
        candidate: dict[str, Any],
    ) -> str:
        content = candidate.get("content")

        if not isinstance(content, dict):
            raise ValueError("Gemini candidate has no content")  # noqa: TRY004

        parts = content.get("parts")

        if not isinstance(parts, list):
            raise ValueError("Gemini content has no parts")  # noqa: TRY004

        texts: list[str] = []

        for part in parts:
            if not isinstance(part, dict):
                continue

            text = part.get("text")

            if isinstance(text, str):
                texts.append(text)

        if not texts:
            raise ValueError("Gemini response has no text parts")

        # Não adicionamos separadores inventados.
        # Os próprios parts preservam \n quando necessário.
        return "".join(texts)

    def _grounding_metadata(
        self,
        candidate: dict[str, Any],
    ) -> dict[str, Any]:
        metadata = candidate.get("groundingMetadata")

        return metadata if isinstance(metadata, dict) else {}

    def _extract_search_queries(
        self,
        candidate: dict[str, Any],
    ) -> list[str]:
        metadata = self._grounding_metadata(candidate)
        queries = metadata.get("webSearchQueries")

        if not isinstance(queries, list):
            return []

        return [
            query
            for query in queries
            if isinstance(query, str) and query.strip()
        ]

    def _extract_citations(
        self,
        candidate: dict[str, Any],
    ) -> list[NormalizedCitation]:
        metadata = self._grounding_metadata(candidate)
        chunks = metadata.get("groundingChunks")

        if not isinstance(chunks, list):
            return []

        result: list[NormalizedCitation] = []

        for index, chunk in enumerate(chunks):
            if not isinstance(chunk, dict):
                continue

            web = chunk.get("web")

            # GroundingChunk também pode representar outros tipos.
            # Neste normalizer estamos interessados nas fontes Web.
            if not isinstance(web, dict):
                continue

            uri = self._optional_string(web.get("uri"))

            if uri is None:
                continue

            result.append(
                NormalizedCitation(
                    source_index=index,
                    url=uri,
                    title=self._optional_string(web.get("title")),
                )
            )

        return result

    def _extract_citation_supports(
        self,
        candidate: dict[str, Any],
    ) -> list[NormalizedCitationSupport]:
        metadata = self._grounding_metadata(candidate)
        supports = metadata.get("groundingSupports")

        if not isinstance(supports, list):
            return []

        web_source_indices = {
            citation.source_index
            for citation in self._extract_citations(candidate)
        }
        result: list[NormalizedCitationSupport] = []

        for support in supports:
            if not isinstance(support, dict) or not support:
                continue

            segment = support.get("segment")

            if not isinstance(segment, dict):
                segment = {}

            indices = support.get("groundingChunkIndices")

            if not isinstance(indices, list):
                indices = []

            source_indices = [
                value
                for value in indices
                if (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and value >= 0
                    and value in web_source_indices
                )
            ]

            # A support without a segment or a valid Web source carries no
            # usable citation relationship in the v1 canonical model.
            has_segment_data = any(
                self._optional_int(segment.get(key)) is not None
                or self._optional_string(segment.get(key)) is not None
                for key in ("startIndex", "endIndex", "text")
            )
            if not has_segment_data and not source_indices:
                continue

            result.append(
                NormalizedCitationSupport(
                    start_index=self._optional_int(
                        segment.get("startIndex")
                    ),
                    end_index=self._optional_int(
                        segment.get("endIndex")
                    ),
                    text=self._optional_string(
                        segment.get("text")
                    ),
                    source_indices=source_indices,
                )
            )

        return result

    def _search_was_observed(
        self,
        candidate: dict[str, Any],
    ) -> bool:
        metadata = self._grounding_metadata(candidate)

        queries = metadata.get("webSearchQueries")
        search_entry_point = metadata.get("searchEntryPoint")

        has_queries = (
            isinstance(queries, list)
            and any(
                isinstance(query, str) and query.strip()
                for query in queries
            )
        )

        has_web_chunk = bool(self._extract_citations(candidate))
        has_search_entry_point = isinstance(search_entry_point, dict)

        return has_queries or has_web_chunk or has_search_entry_point

    @staticmethod
    def _optional_string(value: Any) -> str | None:
        if isinstance(value, str) and value.strip():
            return value

        return None

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        if isinstance(value, int) and not isinstance(value, bool):
            return value

        return None
