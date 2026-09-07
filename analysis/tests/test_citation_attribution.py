from __future__ import annotations

from uuid import UUID

import pytest

from agent_visibility_analysis.normalization.model import (
    NormalizationProvenance,
    NormalizationStatus,
    NormalizedCitation,
    NormalizedCitationSupport,
    NormalizedProbe,
    NormalizedResponse,
    NormalizedSearch,
    NormalizedTarget,
)
from agent_visibility_analysis.probe_analysis.citation_attribution import (
    CitationAttributionAnalyzer,
    InvalidCitationAttribution,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    CitationSupportLocalizationStatus,
    EntityDefinition,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


def citation(
    source_index: int,
    *,
    url: str = "https://example.test/source",
    title: str | None = None,
) -> NormalizedCitation:
    return NormalizedCitation(
        source_index=source_index,
        url=url,
        title=title,
    )


def support(
    *,
    source_indices: list[int],
    start_index: int | None = None,
    end_index: int | None = None,
    text: str | None = None,
) -> NormalizedCitationSupport:
    return NormalizedCitationSupport(
        start_index=start_index,
        end_index=end_index,
        text=text,
        source_indices=source_indices,
    )


def normalized_probe(
    response_text: str | None,
    *,
    citations: list[NormalizedCitation] | None = None,
    supports: list[NormalizedCitationSupport] | None = None,
) -> NormalizedProbe:
    return NormalizedProbe(
        schema_version="1.0",
        run_id=RUN_ID,
        status=(
            NormalizationStatus.NORMALIZED
            if response_text is not None
            else NormalizationStatus.NO_RESPONSE
        ),
        target=NormalizedTarget(
            provider="gemini",
            surface="generate-content",
            requested_model="gemini-test-model",
        ),
        response=(
            NormalizedResponse(text=response_text)
            if response_text is not None
            else None
        ),
        citations=citations or [],
        citation_supports=supports or [],
        search=NormalizedSearch(observed=bool(citations or supports)),
        provenance=NormalizationProvenance(
            response_artifact_id=None,
            response_sha256=None,
            normalizer="gemini-generate-content",
            normalizer_version="1.0.0",
        ),
    )


def mentions_for(
    normalized: NormalizedProbe,
    *entities: EntityDefinition,
):
    return EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(language="pt-BR", entities=list(entities)),
        normalization_id=NORMALIZATION_ID,
    )


def hubspot_definition() -> EntityDefinition:
    return EntityDefinition(
        entity_id=HUBSPOT_ID,
        canonical_name="HubSpot",
    )


def salesforce_definition() -> EntityDefinition:
    return EntityDefinition(
        entity_id=SALESFORCE_ID,
        canonical_name="Salesforce",
    )


def test_source_and_support_are_attributed_by_direct_mention_overlap() -> None:
    text = "HubSpot é fácil de usar."
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=0,
                end_index=len(text),
                text=text,
            )
        ],
    )
    mentions = mentions_for(normalized, hubspot_definition())

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    assert result.ANALYSIS_TYPE == "citation_attribution"
    assert result.run_id == RUN_ID
    assert result.normalization_id == NORMALIZATION_ID
    assert result.citations[0].source_index == 3
    assert result.supports[0].support_index == 0
    assert result.supports[0].source_indices == [3]
    assert result.supports[0].localization_status is (
        CitationSupportLocalizationStatus.PROVIDED_SPAN
    )
    assert result.supports[0].text == text
    assert result.supports[0].entity_ids == [HUBSPOT_ID]


def test_multiple_sparse_sources_on_one_support_are_preserved() -> None:
    text = "HubSpot possui CRM gratuito."
    normalized = normalized_probe(
        text,
        citations=[citation(0), citation(3)],
        supports=[
            support(
                source_indices=[0, 3],
                start_index=0,
                end_index=len(text),
                text=text,
            )
        ],
    )
    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert [source.source_index for source in result.citations] == [0, 3]
    assert result.supports[0].source_indices == [0, 3]


def test_one_support_can_be_attributed_to_multiple_entities() -> None:
    text = "Salesforce oferece mais recursos que HubSpot."
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=0,
                end_index=len(text),
                text=text,
            )
        ],
    )
    mentions = mentions_for(
        normalized,
        salesforce_definition(),
        hubspot_definition(),
    )

    result = CitationAttributionAnalyzer().analyze(normalized, mentions)

    assert result.supports[0].entity_ids == [SALESFORCE_ID, HUBSPOT_ID]


def test_source_without_support_is_preserved() -> None:
    normalized = normalized_probe(
        "HubSpot é conhecida.",
        citations=[citation(3, title="HubSpot source")],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert len(result.citations) == 1
    assert result.citations[0].source_index == 3
    assert result.citations[0].title == "HubSpot source"
    assert result.supports == []


def test_support_without_entity_overlap_remains_unattributed() -> None:
    text = "HubSpot é uma opção conhecida. Ela possui várias integrações."
    start = text.index("Ela")
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=start,
                end_index=len(text),
                text=text[start:],
            )
        ],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert result.supports[0].entity_ids == []


def test_unique_support_text_is_located_deterministically() -> None:
    text = "A análise diz: HubSpot possui CRM gratuito."
    supported_text = "HubSpot possui CRM gratuito."
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[
            support(source_indices=[3], text=supported_text)
        ],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    attributed = result.supports[0]
    assert attributed.localization_status is (
        CitationSupportLocalizationStatus.LOCATED_FROM_TEXT
    )
    assert text[attributed.start : attributed.end] == supported_text
    assert attributed.entity_ids == [HUBSPOT_ID]


def test_ambiguous_support_text_is_preserved_as_unlocatable() -> None:
    text = "HubSpot é popular. HubSpot é conhecida."
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[support(source_indices=[3], text="HubSpot")],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    attributed = result.supports[0]
    assert attributed.localization_status is (
        CitationSupportLocalizationStatus.UNLOCATABLE
    )
    assert attributed.start is None
    assert attributed.end is None
    assert attributed.text == "HubSpot"
    assert attributed.entity_ids == []


def test_support_without_span_or_text_is_unlocatable() -> None:
    normalized = normalized_probe(
        "HubSpot é popular.",
        citations=[citation(3)],
        supports=[support(source_indices=[3])],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert result.supports[0].localization_status is (
        CitationSupportLocalizationStatus.UNLOCATABLE
    )
    assert result.supports[0].entity_ids == []


def test_sparse_source_index_is_not_used_as_citation_list_position() -> None:
    text = "HubSpot possui CRM gratuito."
    normalized = normalized_probe(
        text,
        citations=[citation(7, url="https://source.test/seven")],
        supports=[
            support(
                source_indices=[7],
                start_index=0,
                end_index=len(text),
                text=text,
            )
        ],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert result.citations[0].source_index == 7
    assert result.supports[0].source_indices == [7]
    assert result.supports[0].entity_ids == [HUBSPOT_ID]


def test_unknown_support_source_index_is_rejected() -> None:
    normalized = normalized_probe(
        "HubSpot é popular.",
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[7],
                start_index=0,
                end_index=18,
                text="HubSpot é popular.",
            )
        ],
    )

    with pytest.raises(InvalidCitationAttribution, match="unknown"):
        CitationAttributionAnalyzer().analyze(
            normalized,
            mentions_for(normalized, hubspot_definition()),
        )


def test_support_without_source_indices_is_rejected() -> None:
    normalized = normalized_probe(
        "HubSpot é popular.",
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[],
                start_index=0,
                end_index=18,
                text="HubSpot é popular.",
            )
        ],
    )

    with pytest.raises(InvalidCitationAttribution, match="source_indices"):
        CitationAttributionAnalyzer().analyze(
            normalized,
            mentions_for(normalized, hubspot_definition()),
        )


def test_duplicate_citation_source_index_is_rejected() -> None:
    normalized = normalized_probe(
        "HubSpot é popular.",
        citations=[citation(3), citation(3, url="https://other.test")],
    )

    with pytest.raises(InvalidCitationAttribution, match="unique"):
        CitationAttributionAnalyzer().analyze(
            normalized,
            mentions_for(normalized, hubspot_definition()),
        )


@pytest.mark.parametrize(
    ("start_index", "end_index", "text", "message"),
    [
        (100, 101, "x", "outside"),
        (5, 4, "x", "outside"),
        (0, 7, "Salesforce", "does not match"),
    ],
)
def test_invalid_provided_spans_are_rejected(
    start_index: int,
    end_index: int,
    text: str,
    message: str,
) -> None:
    response_text = "HubSpot é popular."
    normalized = normalized_probe(
        response_text,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=start_index,
                end_index=end_index,
                text=text,
            )
        ],
    )

    with pytest.raises(InvalidCitationAttribution, match=message):
        CitationAttributionAnalyzer().analyze(
            normalized,
            mentions_for(normalized, hubspot_definition()),
        )


def test_missing_response_preserves_sources_and_makes_support_unlocatable() -> None:
    normalized = normalized_probe(
        None,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=0,
                end_index=6,
                text="HubSpot",
            )
        ],
    )
    mentions = mentions_for(normalized, hubspot_definition())

    result = CitationAttributionAnalyzer().analyze(normalized, mentions)

    assert result.text_available is False
    assert [source.source_index for source in result.citations] == [3]
    assert result.supports[0].localization_status is (
        CitationSupportLocalizationStatus.UNLOCATABLE
    )
    assert result.supports[0].entity_ids == []


def test_no_mentioned_entity_does_not_discard_citations() -> None:
    normalized = normalized_probe(
        "Resposta sem marcas.",
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=0,
                end_index=len("Resposta sem marcas."),
                text="Resposta sem marcas.",
            )
        ],
    )
    mentions = mentions_for(normalized, hubspot_definition())

    result = CitationAttributionAnalyzer().analyze(normalized, mentions)

    assert result.text_available is True
    assert len(result.citations) == 1
    assert result.supports[0].entity_ids == []


def test_unicode_and_accented_support_spans_use_python_indexes() -> None:
    text = "😀 HubSpot é fácil de usar."
    supported_text = "HubSpot é fácil"
    start = text.index(supported_text)
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=start,
                end_index=start + len(supported_text),
                text=supported_text,
            )
        ],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    attributed = result.supports[0]
    assert text[attributed.start : attributed.end] == supported_text
    assert attributed.entity_ids == [HUBSPOT_ID]


def test_duplicate_mentions_of_one_entity_are_deduplicated() -> None:
    text = "HubSpot é simples. HubSpot é conhecida."
    normalized = normalized_probe(
        text,
        citations=[citation(3)],
        supports=[
            support(
                source_indices=[3],
                start_index=0,
                end_index=len(text),
                text=text,
            )
        ],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert result.supports[0].entity_ids == [HUBSPOT_ID]


def test_url_or_title_does_not_create_entity_attribution() -> None:
    normalized = normalized_probe(
        "Ela é popular.",
        citations=[
            citation(
                3,
                url="https://hubspot.com/features",
                title="HubSpot features",
            )
        ],
        supports=[
            support(
                source_indices=[3],
                start_index=0,
                end_index=len("Ela é popular."),
                text="Ela é popular.",
            )
        ],
    )

    result = CitationAttributionAnalyzer().analyze(
        normalized,
        mentions_for(normalized, hubspot_definition()),
    )

    assert result.supports[0].entity_ids == []
