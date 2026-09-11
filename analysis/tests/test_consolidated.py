from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import orjson
import pytest

from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.consolidated import (
    ConsolidatedProbeIntegrityError,
    ConsolidatedProbeService,
    ConsolidatedProbeSourceInvalid,
    ConsolidatedProbeSourceNotFound,
)
from agent_visibility_analysis.probe_analysis.model import (
    CitationAttributionAnalysis,
    CitationSourceObservation,
    CitationSupportAttribution,
    CitationSupportLocalizationStatus,
    ConsolidatedProbeSelection,
    EntityMention,
    EntityPerception,
    EntityRanking,
    EntityRecommendation,
    PerceptionAnalysis,
    PerceptionEvidence,
    PerceptionPolarity,
    ProbeAnalysis,
    RankingAnalysis,
    RankingRelation,
    RecommendationAnalysis,
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
UNKNOWN_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")

ENTITY_MENTION_ID = UUID("11111111-1111-1111-1111-111111111111")
RECOMMENDATION_ID = UUID("22222222-2222-2222-2222-222222222222")
PERCEPTION_ID = UUID("33333333-3333-3333-3333-333333333333")
RANKING_ID = UUID("44444444-4444-4444-4444-444444444444")
CITATION_ID = UUID("55555555-5555-5555-5555-555555555555")


class MemoryAnalysisStore:
    def __init__(self) -> None:
        self.documents: dict[UUID, PersistedProbeAnalysis] = {}
        self._saved: dict[tuple[str, str], UUID] = {}

    def add(
        self,
        analysis_id: UUID,
        analysis: Any,
        *,
        analysis_type: str | None = None,
        document: dict[str, Any] | None = None,
    ) -> None:
        persisted_document = (
            document if document is not None else analysis.model_dump(mode="json")
        )
        document_sha256 = sha256(
            orjson.dumps(persisted_document, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()
        actual_type = analysis_type or analysis.ANALYSIS_TYPE
        self.documents[analysis_id] = PersistedProbeAnalysis(
            id=analysis_id,
            run_id=analysis.run_id,
            normalization_id=analysis.normalization_id,
            analysis_type=actual_type,
            schema_version=analysis.schema_version,
            normalization_status=analysis.normalization_status.value,
            analyzer=analysis.analyzer,
            analyzer_version=analysis.analyzer_version,
            judge=getattr(analysis, "judge", None),
            judge_version=getattr(analysis, "judge_version", None),
            provider=getattr(analysis, "provider", None),
            requested_model=getattr(analysis, "requested_model", None),
            reported_model=getattr(analysis, "reported_model", None),
            prompt_version=getattr(analysis, "prompt_version", None),
            execution_key=f"execution-{analysis_id}",
            document=persisted_document,
            document_sha256=document_sha256,
            created_at=datetime.now(UTC),
        )

    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None:
        return self.documents.get(analysis_id)

    def save(self, analysis_type: str, analysis: Any) -> UUID:
        document = analysis.model_dump(mode="json")
        document_sha256 = sha256(
            orjson.dumps(document, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()
        key = (analysis_type, document_sha256)
        existing = self._saved.get(key)
        if existing is not None:
            return existing
        analysis_id = uuid4()
        self._saved[key] = analysis_id
        self.add(analysis_id, analysis, analysis_type=analysis_type)
        return analysis_id


def _selection() -> ConsolidatedProbeSelection:
    return ConsolidatedProbeSelection(
        entity_mention_analysis_id=ENTITY_MENTION_ID,
        recommendation_analysis_id=RECOMMENDATION_ID,
        perception_analysis_id=PERCEPTION_ID,
        ranking_analysis_id=RANKING_ID,
        citation_attribution_analysis_id=CITATION_ID,
    )


def _common_kwargs() -> dict[str, Any]:
    return {
        "run_id": RUN_ID,
        "normalization_id": NORMALIZATION_ID,
        "schema_version": "1.0",
        "normalization_status": NormalizationStatus.NORMALIZED,
        "language": "pt-BR",
        "text_available": True,
    }


def _source_documents() -> dict[str, Any]:
    evidence = RecommendationEvidence(
        start=0,
        end=22,
        text="Eu escolheria HubSpot.",
    )
    return {
        "entity_mention": ProbeAnalysis(
            **_common_kwargs(),
            analyzer="entity-mention",
            analyzer_version="1.0.0",
            entities=[
                EntityMention(
                    entity_id=HUBSPOT_ID,
                    canonical_name="HubSpot",
                    mentioned=True,
                    mentions=[],
                ),
                EntityMention(
                    entity_id=SALESFORCE_ID,
                    canonical_name="Salesforce",
                    mentioned=True,
                    mentions=[],
                ),
            ],
        ),
        "recommendation": RecommendationAnalysis(
            **_common_kwargs(),
            analyzer="recommendation",
            analyzer_version="1.0.0",
            judge="recommendation-judge",
            judge_version="1.0.0",
            provider="ollama",
            requested_model="qwen2.5:14b",
            reported_model="qwen2.5:14b",
            prompt_version="recommendation-prompt-1.0.0",
            entities=[
                EntityRecommendation(
                    entity_id=SALESFORCE_ID,
                    decision=RecommendationDecision.NEUTRAL,
                    strength=RecommendationStrength.NONE,
                    explicitly_recommended=False,
                    explicitly_discouraged=False,
                    evidence=[evidence],
                ),
                EntityRecommendation(
                    entity_id=HUBSPOT_ID,
                    decision=RecommendationDecision.RECOMMENDED,
                    strength=RecommendationStrength.PRIMARY,
                    explicitly_recommended=True,
                    explicitly_discouraged=False,
                    evidence=[evidence],
                ),
            ],
        ),
        "perception": PerceptionAnalysis(
            **_common_kwargs(),
            analyzer="perception",
            analyzer_version="1.0.0",
            judge="perception-judge",
            judge_version="1.0.0",
            provider="gemini",
            requested_model="gemini-test-model",
            reported_model="gemini-reported-model",
            prompt_version="perception-prompt-1.0.0",
            entities=[
                EntityPerception(
                    entity_id=SALESFORCE_ID,
                    perceptions=[],
                ),
                EntityPerception(
                    entity_id=HUBSPOT_ID,
                    perceptions=[
                        PerceptionEvidence(
                            start=0,
                            end=22,
                            text="Eu escolheria HubSpot.",
                            polarity=PerceptionPolarity.POSITIVE,
                        )
                    ],
                ),
            ],
        ),
        "ranking": RankingAnalysis(
            **_common_kwargs(),
            analyzer="ranking",
            analyzer_version="1.0.0",
            judge="ranking-judge",
            judge_version="1.0.0",
            provider="ollama",
            requested_model="qwen2.5:14b",
            reported_model="qwen2.5:14b",
            prompt_version="ranking-prompt-1.0.0",
            entities=[
                EntityRanking(
                    entity_id=SALESFORCE_ID,
                    position=None,
                    explicitly_ranked=False,
                    evidence=[],
                ),
                EntityRanking(
                    entity_id=HUBSPOT_ID,
                    position=None,
                    explicitly_ranked=False,
                    evidence=[],
                ),
            ],
            relations=[
                RankingRelation(
                    ahead_entity_id=HUBSPOT_ID,
                    behind_entity_id=SALESFORCE_ID,
                    evidence=[],
                )
            ],
        ),
        "citation_attribution": CitationAttributionAnalysis(
            **_common_kwargs(),
            analyzer="citation-attribution",
            analyzer_version="1.0.0",
            citations=[
                CitationSourceObservation(
                    source_index=3,
                    url="https://example.test/hubspot",
                    title="HubSpot source",
                )
            ],
            supports=[
                CitationSupportAttribution(
                    support_index=7,
                    source_indices=[3],
                    localization_status=(
                        CitationSupportLocalizationStatus.PROVIDED_SPAN
                    ),
                    start=0,
                    end=22,
                    text="Eu escolheria HubSpot.",
                    entity_ids=[HUBSPOT_ID],
                )
            ],
        ),
    }


def _store_with_sources(
    documents: dict[str, Any] | None = None,
) -> MemoryAnalysisStore:
    store = MemoryAnalysisStore()
    for analysis_id, source_name in (
        (ENTITY_MENTION_ID, "entity_mention"),
        (RECOMMENDATION_ID, "recommendation"),
        (PERCEPTION_ID, "perception"),
        (RANKING_ID, "ranking"),
        (CITATION_ID, "citation_attribution"),
    ):
        source = (documents or _source_documents())[source_name]
        store.add(analysis_id, source)
    return store


def test_consolidates_five_explicit_sources_and_joins_by_entity_id() -> None:
    store = _store_with_sources()
    result = ConsolidatedProbeService(store).consolidate(_selection())

    assert result.ANALYSIS_TYPE == "consolidated_probe"
    assert result.analyzer == "consolidated-probe"
    assert result.analyzer_version == "1.0.0"
    assert [entity.entity_id for entity in result.entities] == [
        HUBSPOT_ID,
        SALESFORCE_ID,
    ]
    assert result.entities[0].recommendation.decision is (
        RecommendationDecision.RECOMMENDED
    )
    assert result.entities[0].citation_support_indices == [7]
    assert result.entities[1].citation_support_indices == []
    assert result.ranking_relations == _source_documents()["ranking"].relations
    assert result.citations == _source_documents()["citation_attribution"].citations
    assert result.citation_supports == (
        _source_documents()["citation_attribution"].supports
    )

    assert result.sources.entity_mention.analysis_id == ENTITY_MENTION_ID
    assert result.sources.recommendation.analysis_id == RECOMMENDATION_ID
    assert result.sources.perception.analysis_id == PERCEPTION_ID
    assert result.sources.ranking.analysis_id == RANKING_ID
    assert result.sources.citation_attribution.analysis_id == CITATION_ID
    assert result.sources.recommendation.document_sha256 == (
        store.documents[RECOMMENDATION_ID].document_sha256
    )


def test_consolidation_does_not_infer_ranking_from_recommendation() -> None:
    result = ConsolidatedProbeService(_store_with_sources()).consolidate(_selection())

    hubspot = next(
        entity for entity in result.entities if entity.entity_id == HUBSPOT_ID
    )
    assert hubspot.recommendation.decision is RecommendationDecision.RECOMMENDED
    assert hubspot.ranking.position is None
    assert hubspot.ranking.explicitly_ranked is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")),
        ("normalization_id", UUID("99999999-9999-9999-9999-999999999999")),
        ("context_id", UUID("88888888-8888-8888-8888-888888888888")),
        ("context_sha256", "8" * 64),
        ("schema_version", "2.0"),
        ("normalization_status", NormalizationStatus.PARSE_ERROR),
        ("language", "en-US"),
        ("text_available", False),
    ],
)
def test_cross_document_integrity_is_required(field: str, value: Any) -> None:
    documents = _source_documents()
    documents["perception"] = documents["perception"].model_copy(update={field: value})

    with pytest.raises(ConsolidatedProbeIntegrityError, match=field):
        ConsolidatedProbeService(_store_with_sources(documents)).consolidate(
            _selection()
        )


def test_missing_source_id_is_visible() -> None:
    store = _store_with_sources()
    del store.documents[CITATION_ID]

    with pytest.raises(ConsolidatedProbeSourceNotFound):
        ConsolidatedProbeService(store).consolidate(_selection())


def test_source_type_mismatch_is_visible() -> None:
    store = _store_with_sources()
    store.documents[ENTITY_MENTION_ID] = store.documents[RECOMMENDATION_ID]

    with pytest.raises(ConsolidatedProbeSourceInvalid, match="expected"):
        ConsolidatedProbeService(store).consolidate(_selection())


def test_invalid_persisted_source_document_is_visible() -> None:
    documents = _source_documents()
    store = _store_with_sources(documents)
    store.add(
        ENTITY_MENTION_ID,
        documents["entity_mention"],
        document={"run_id": "not-a-probe-analysis"},
    )

    with pytest.raises(ConsolidatedProbeSourceInvalid, match="invalid"):
        ConsolidatedProbeService(store).consolidate(_selection())


@pytest.mark.parametrize("source_name", ["recommendation", "perception", "ranking"])
def test_atomic_entity_sets_must_match_entity_mention(source_name: str) -> None:
    documents = _source_documents()
    source = documents[source_name]
    documents[source_name] = source.model_copy(update={"entities": source.entities[:1]})

    with pytest.raises(ConsolidatedProbeIntegrityError, match=source_name):
        ConsolidatedProbeService(_store_with_sources(documents)).consolidate(
            _selection()
        )


def test_duplicate_recommendation_entity_ids_are_rejected() -> None:
    documents = _source_documents()
    recommendation = documents["recommendation"]
    documents["recommendation"] = recommendation.model_copy(
        update={
            "entities": [
                recommendation.entities[0],
                recommendation.entities[0],
            ]
        }
    )

    with pytest.raises(ConsolidatedProbeIntegrityError, match="duplicate"):
        ConsolidatedProbeService(_store_with_sources(documents)).consolidate(
            _selection()
        )


@pytest.mark.parametrize("source_name", ["perception", "ranking"])
def test_unknown_atomic_entity_ids_are_rejected(source_name: str) -> None:
    documents = _source_documents()
    source = documents[source_name]
    unknown_entity = source.entities[0].model_copy(update={"entity_id": UNKNOWN_ID})
    documents[source_name] = source.model_copy(
        update={"entities": [unknown_entity, *source.entities[1:]]}
    )

    with pytest.raises(ConsolidatedProbeIntegrityError, match="unknown"):
        ConsolidatedProbeService(_store_with_sources(documents)).consolidate(
            _selection()
        )


def test_duplicate_entity_ids_are_not_hidden_by_a_dict() -> None:
    documents = _source_documents()
    mention = documents["entity_mention"]
    documents["entity_mention"] = mention.model_copy(
        update={"entities": [mention.entities[0], mention.entities[0]]}
    )

    with pytest.raises(ConsolidatedProbeIntegrityError, match="duplicate"):
        ConsolidatedProbeService(_store_with_sources(documents)).consolidate(
            _selection()
        )


def test_unknown_citation_entity_id_is_rejected() -> None:
    documents = _source_documents()
    citation = documents["citation_attribution"]
    invalid_support = citation.supports[0].model_copy(
        update={"entity_ids": [UNKNOWN_ID]}
    )
    documents["citation_attribution"] = citation.model_copy(
        update={"supports": [invalid_support]}
    )

    with pytest.raises(ConsolidatedProbeIntegrityError, match="unknown"):
        ConsolidatedProbeService(_store_with_sources(documents)).consolidate(
            _selection()
        )


def test_same_selection_is_idempotent_and_new_source_selection_coexists() -> None:
    store = _store_with_sources()
    service = ConsolidatedProbeService(store)

    first_id = service.consolidate_and_persist(_selection())
    second_id = service.consolidate_and_persist(_selection())
    assert first_id == second_id

    variant_id = UUID("66666666-6666-6666-6666-666666666666")
    variant = _source_documents()["recommendation"].model_copy(
        update={"analyzer_version": "1.1.0"}
    )
    store.add(variant_id, variant)
    variant_selection = _selection().model_copy(
        update={"recommendation_analysis_id": variant_id}
    )

    third_id = service.consolidate_and_persist(variant_selection)
    assert third_id != first_id
