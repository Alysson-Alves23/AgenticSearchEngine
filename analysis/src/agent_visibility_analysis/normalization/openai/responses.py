from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_visibility_analysis.normalization.model import (
    NormalizedCitation,
    NormalizedCitationSupport,
    NormalizedResponse,
    NormalizedSearch,
    ProviderNormalizationResult,
)


@dataclass(frozen=True)
class _OutputTextPart:
    text: str
    annotations: list[Any]
    response_offset: int


class OpenAiResponsesNormalizer:
    """Normalize a completed OpenAI Responses API payload in memory."""

    NAME = "openai-responses"
    VERSION = "1.0.0"

    def normalize_response(
        self,
        payload: dict[str, Any],
    ) -> ProviderNormalizationResult:
        if payload.get("status") != "completed":
            raise ValueError("OpenAI response is not completed")

        output = payload.get("output")
        if not isinstance(output, list):
            raise ValueError("OpenAI response has no output")  # noqa: TRY004

        parts, refusal_observed = self._extract_output_text_parts(output)
        if not parts and not refusal_observed:
            raise ValueError("OpenAI response has no output text or refusal")

        response_text = "".join(part.text for part in parts)
        citations, supports = self._extract_citations(parts)
        search_observed, queries = self._extract_search(output)

        return ProviderNormalizationResult(
            response=(NormalizedResponse(text=response_text) if parts else None),
            citations=citations,
            citation_supports=supports,
            search=NormalizedSearch(
                observed=search_observed or bool(citations),
                queries=queries,
            ),
            reported_model=self._optional_string(payload.get("model")),
        )

    def _extract_output_text_parts(
        self,
        output: list[Any],
    ) -> tuple[list[_OutputTextPart], bool]:
        parts: list[_OutputTextPart] = []
        refusal_observed = False
        response_offset = 0

        for item in output:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            if item.get("role") != "assistant":
                continue

            content = item.get("content")
            if not isinstance(content, list):
                raise ValueError("OpenAI assistant message has no content")  # noqa: TRY004

            for content_part in content:
                if not isinstance(content_part, dict):
                    continue
                part_type = content_part.get("type")
                if part_type == "refusal":
                    refusal_observed = True
                    continue
                if part_type != "output_text":
                    continue

                text = content_part.get("text")
                if not isinstance(text, str):
                    raise ValueError("OpenAI output_text has no text")  # noqa: TRY004
                annotations = content_part.get("annotations", [])
                if not isinstance(annotations, list):
                    raise TypeError("OpenAI output_text annotations are not a list")

                parts.append(
                    _OutputTextPart(
                        text=text,
                        annotations=annotations,
                        response_offset=response_offset,
                    )
                )
                response_offset += len(text)

        return parts, refusal_observed

    def _extract_citations(
        self,
        parts: list[_OutputTextPart],
    ) -> tuple[list[NormalizedCitation], list[NormalizedCitationSupport]]:
        citations: list[NormalizedCitation] = []
        supports: list[NormalizedCitationSupport] = []
        source_index_by_url: dict[str, int] = {}

        for part in parts:
            for annotation in part.annotations:
                if (
                    not isinstance(annotation, dict)
                    or annotation.get("type") != "url_citation"
                ):
                    continue

                url = self._optional_string(annotation.get("url"))
                if url is None:
                    raise ValueError("OpenAI URL citation has no URL")

                local_start = self._required_index(
                    annotation.get("start_index"),
                    "start_index",
                )
                local_end = self._required_index(
                    annotation.get("end_index"),
                    "end_index",
                )
                if (
                    local_start < 0
                    or local_start >= local_end
                    or local_end > len(part.text)
                ):
                    raise ValueError("OpenAI URL citation span is outside output text")

                source_index = source_index_by_url.get(url)
                if source_index is None:
                    source_index = len(citations)
                    source_index_by_url[url] = source_index
                    citations.append(
                        NormalizedCitation(
                            source_index=source_index,
                            url=url,
                            title=self._optional_string(annotation.get("title")),
                        )
                    )

                start = part.response_offset + local_start
                end = part.response_offset + local_end
                supports.append(
                    NormalizedCitationSupport(
                        start_index=start,
                        end_index=end,
                        text=part.text[local_start:local_end],
                        source_indices=[source_index],
                    )
                )

        return citations, supports

    def _extract_search(
        self,
        output: list[Any],
    ) -> tuple[bool, list[str]]:
        observed = False
        queries: list[str] = []

        for item in output:
            if not isinstance(item, dict) or item.get("type") != "web_search_call":
                continue
            observed = True
            action = item.get("action")
            if not isinstance(action, dict):
                continue

            action_queries = action.get("queries")
            if isinstance(action_queries, list):
                valid_queries = [
                    query
                    for query in action_queries
                    if isinstance(query, str) and query.strip()
                ]
                if valid_queries:
                    queries.extend(valid_queries)
                    continue

            query = self._optional_string(action.get("query"))
            if query is not None:
                queries.append(query)

        return observed, queries

    @staticmethod
    def _optional_string(value: Any) -> str | None:
        if isinstance(value, str) and value.strip():
            return value
        return None

    @staticmethod
    def _required_index(value: Any, field: str) -> int:
        if not isinstance(value, int) or isinstance(value, bool):
            raise TypeError(f"OpenAI URL citation {field} is not an integer")
        return value
