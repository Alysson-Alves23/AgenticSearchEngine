from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

from agent_visibility_analysis.metrics.calculator import (
    ConsolidatedMetricInput,
    MetricsCalculationError,
    MetricsCalculator,
)
from agent_visibility_analysis.metrics.model import (
    CompetitiveWinRate,
    MetricCoverage,
    MetricExclusions,
    MetricScope,
    MetricSnapshot,
    MetricValue,
    canonical_document_sha256,
    scope_sha256,
)
from agent_visibility_analysis.metrics.service import (
    MetricSourceInvalid,
    MetricSourceNotFound,
    MetricsService,
)
from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationSourceObservation,
    CitationSupportAttribution,
    CitationSupportLocalizationStatus,
    ConsolidatedEntityObservation,
    ConsolidatedProbeAnalysis,
    ConsolidatedProbeSources,
    EntityMention,
    EntityPerception,
    EntityRanking,
    EntityRecommendation,
    RankingRelation,
    RecommendationDecision,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)

HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
PIPEDRIVE_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")
OTHER_ID = UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")


def _uuid(number: int) -> UUID:
    return UUID(int=number)


def _sources() -> ConsolidatedProbeSources:
    return ConsolidatedProbeSources(
        entity_mention=AnalysisComponentReference(
            analysis_id=_uuid(1001),
            analysis_type="entity_mention",
            document_sha256="1" * 64,
        ),
        recommendation=AnalysisComponentReference(
            analysis_id=_uuid(1002),
            analysis_type="recommendation",
            document_sha256="2" * 64,
        ),
        perception=AnalysisComponentReference(
            analysis_id=_uuid(1003),
            analysis_type="perception",
            document_sha256="3" * 64,
        ),
        ranking=AnalysisComponentReference(
            analysis_id=_uuid(1004),
            analysis_type="ranking",
            document_sha256="4" * 64,
        ),
        citation_attribution=AnalysisComponentReference(
            analysis_id=_uuid(1005),
            analysis_type="citation_attribution",
            document_sha256="5" * 64,
        ),
    )


def _document(
    run_number: int,
    entity_ids: list[UUID],
    *,
    mentioned: set[UUID] | None = None,
    recommendations: dict[UUID, RecommendationDecision] | None = None,
    positions: dict[UUID, int | None] | None = None,
    citation_supports: dict[UUID, list[int]] | None = None,
    relations: list[tuple[UUID, UUID]] | None = None,
    status: NormalizationStatus = NormalizationStatus.NORMALIZED,
    text_available: bool = True,
    language: str = "pt-BR",
    normalization_id: UUID | None = None,
) -> ConsolidatedProbeAnalysis:
    mentioned = mentioned or set()
    recommendations = recommendations or {}
    positions = positions or {}
    citation_supports = citation_supports or {}
    relations = relations or []
    entities: list[ConsolidatedEntityObservation] = []
    for entity_id in entity_ids:
        decision = recommendations.get(entity_id, RecommendationDecision.NEUTRAL)
        strength = (
            RecommendationStrength.PRIMARY
            if decision is RecommendationDecision.RECOMMENDED
            else RecommendationStrength.NONE
        )
        position = positions.get(entity_id)
        entities.append(
            ConsolidatedEntityObservation(
                entity_id=entity_id,
                mention=EntityMention(
                    entity_id=entity_id,
                    canonical_name=str(entity_id),
                    mentioned=entity_id in mentioned,
                    mentions=[],
                ),
                recommendation=EntityRecommendation(
                    entity_id=entity_id,
                    decision=decision,
                    strength=strength,
                    explicitly_recommended=(
                        decision is RecommendationDecision.RECOMMENDED
                    ),
                    explicitly_discouraged=(
                        decision is RecommendationDecision.DISCOURAGED
                    ),
                    evidence=[],
                ),
                perception=EntityPerception(
                    entity_id=entity_id,
                    perceptions=[],
                ),
                ranking=EntityRanking(
                    entity_id=entity_id,
                    position=position,
                    explicitly_ranked=position is not None,
                    evidence=[],
                ),
                citation_support_indices=citation_supports.get(entity_id, []),
            )
        )
    return ConsolidatedProbeAnalysis(
        run_id=_uuid(run_number),
        normalization_id=normalization_id or _uuid(2000 + run_number),
        schema_version="1.0",
        normalization_status=status,
        language=language,
        text_available=text_available,
        analyzer="consolidated-probe",
        analyzer_version="1.0.0",
        sources=_sources(),
        entities=entities,
        ranking_relations=[
            RankingRelation(
                ahead_entity_id=ahead,
                behind_entity_id=behind,
                evidence=[],
            )
            for ahead, behind in relations
        ],
        citations=[],
        citation_supports=[],
    )


def _input(
    analysis_id_number: int,
    document: ConsolidatedProbeAnalysis,
) -> ConsolidatedMetricInput:
    return ConsolidatedMetricInput(
        reference=AnalysisComponentReference(
            analysis_id=_uuid(analysis_id_number),
            analysis_type="consolidated_probe",
            document_sha256=canonical_document_sha256(document),
        ),
        document=document,
    )


class MemoryAnalysisStore:
    def __init__(self, inputs: list[ConsolidatedMetricInput]) -> None:
        self.documents: dict[UUID, PersistedProbeAnalysis] = {}
        for item in inputs:
            document = item.document
            self.documents[item.reference.analysis_id] = PersistedProbeAnalysis(
                id=item.reference.analysis_id,
                run_id=document.run_id,
                normalization_id=document.normalization_id,
                analysis_type=item.reference.analysis_type,
                schema_version=document.schema_version,
                normalization_status=document.normalization_status.value,
                analyzer=document.analyzer,
                analyzer_version=document.analyzer_version,
                judge=None,
                judge_version=None,
                provider=None,
                requested_model=None,
                reported_model=None,
                prompt_version=None,
                execution_key="test",
                document=document.model_dump(mode="json"),
                document_sha256=item.reference.document_sha256,
                created_at=datetime.now(UTC),
            )

    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None:
        return self.documents.get(analysis_id)


def test_denominators_are_per_entity_and_not_total_scope() -> None:
    inputs: list[ConsolidatedMetricInput] = []
    for number in range(1, 11):
        entities = [HUBSPOT_ID]
        if number <= 6:
            entities.append(SALESFORCE_ID)
        inputs.append(
            _input(
                3000 + number,
                _document(
                    number,
                    entities,
                    mentioned={
                        entity_id
                        for entity_id in entities
                        if (entity_id == HUBSPOT_ID and number <= 4)
                        or (entity_id == SALESFORCE_ID and number <= 3)
                    },
                ),
            )
        )

    result = MetricsCalculator().calculate(inputs)
    metrics = {entity.entity_id: entity for entity in result.entities}

    assert metrics[HUBSPOT_ID].mention_share.numerator == 4
    assert metrics[HUBSPOT_ID].mention_share.denominator == 10
    assert metrics[SALESFORCE_ID].mention_share.numerator == 3
    assert metrics[SALESFORCE_ID].mention_share.denominator == 6


def test_eligibility_excludes_non_normalized_probes_and_records_coverage() -> None:
    inputs = [
        _input(4001, _document(1, [HUBSPOT_ID], mentioned={HUBSPOT_ID})),
        _input(4002, _document(2, [HUBSPOT_ID], mentioned={HUBSPOT_ID})),
        _input(4003, _document(3, [HUBSPOT_ID])),
        _input(
            4004,
            _document(4, [HUBSPOT_ID], status=NormalizationStatus.NO_RESPONSE),
        ),
        _input(
            4005,
            _document(5, [HUBSPOT_ID], status=NormalizationStatus.PARSE_ERROR),
        ),
    ]

    result = MetricsCalculator().calculate(inputs)
    hubspot = result.entities[0]

    assert result.coverage.selected_probe_count == 5
    assert result.coverage.eligible_probe_count == 3
    assert result.coverage.excluded_probe_count == 2
    assert result.coverage.exclusions.no_response == 1
    assert result.coverage.exclusions.parse_error == 1
    assert hubspot.mention_share.denominator == 3


def test_text_unavailable_is_not_negative_evidence() -> None:
    result = MetricsCalculator().calculate(
        [
            _input(
                4101,
                _document(1, [HUBSPOT_ID], text_available=False),
            )
        ]
    )

    assert result.coverage.exclusions.text_unavailable == 1
    assert result.entities[0].mention_share.model_dump() == {
        "numerator": 0,
        "denominator": 0,
        "value": None,
    }


def test_recommendation_share_counts_only_recommended() -> None:
    result = MetricsCalculator().calculate(
        [
            _input(
                4201,
                _document(
                    1,
                    [HUBSPOT_ID, SALESFORCE_ID, PIPEDRIVE_ID, OTHER_ID],
                    recommendations={
                        HUBSPOT_ID: RecommendationDecision.RECOMMENDED,
                        SALESFORCE_ID: RecommendationDecision.DISCOURAGED,
                        PIPEDRIVE_ID: RecommendationDecision.NEUTRAL,
                        OTHER_ID: RecommendationDecision.UNCERTAIN,
                    },
                ),
            )
        ]
    )
    metrics = {entity.entity_id: entity for entity in result.entities}

    assert metrics[HUBSPOT_ID].recommendation_share.value == 1.0
    assert metrics[SALESFORCE_ID].recommendation_share.value == 0.0
    assert metrics[PIPEDRIVE_ID].recommendation_share.value == 0.0
    assert metrics[OTHER_ID].recommendation_share.value == 0.0


def test_ranking_shares_require_absolute_positions() -> None:
    result = MetricsCalculator().calculate(
        [
            _input(
                4301,
                _document(
                    1,
                    [HUBSPOT_ID, SALESFORCE_ID, PIPEDRIVE_ID, OTHER_ID],
                    positions={
                        HUBSPOT_ID: 1,
                        SALESFORCE_ID: 2,
                        PIPEDRIVE_ID: 3,
                        OTHER_ID: 4,
                    },
                    relations=[(HUBSPOT_ID, SALESFORCE_ID)],
                    recommendations={
                        HUBSPOT_ID: RecommendationDecision.RECOMMENDED
                    },
                ),
            ),
            _input(
                4302,
                _document(
                    2,
                    [HUBSPOT_ID],
                    relations=[],
                    recommendations={
                        HUBSPOT_ID: RecommendationDecision.RECOMMENDED
                    },
                ),
            ),
        ]
    )
    metrics = {entity.entity_id: entity for entity in result.entities}

    assert metrics[HUBSPOT_ID].top_1_share.numerator == 1
    assert metrics[HUBSPOT_ID].top_1_share.denominator == 2
    assert metrics[HUBSPOT_ID].top_3_share.numerator == 1
    assert metrics[SALESFORCE_ID].top_3_share.value == 1.0
    assert metrics[PIPEDRIVE_ID].top_3_share.value == 1.0
    assert metrics[OTHER_ID].top_3_share.value == 0.0


def test_citation_share_counts_one_per_probe_not_one_per_support() -> None:
    document = _document(
        1,
        [HUBSPOT_ID, SALESFORCE_ID],
        citation_supports={HUBSPOT_ID: [1, 2, 3, 4, 5]},
    ).model_copy(
        update={
            "citations": [
                CitationSourceObservation(
                    source_index=1,
                    url="https://example.test/source",
                )
            ],
            "citation_supports": [
                CitationSupportAttribution(
                    support_index=index,
                    source_indices=[1],
                    localization_status=(
                        CitationSupportLocalizationStatus.UNLOCATABLE
                    ),
                    entity_ids=[HUBSPOT_ID],
                )
                for index in range(1, 6)
            ],
        }
    )
    result = MetricsCalculator().calculate([_input(4401, document)])
    metrics = {entity.entity_id: entity for entity in result.entities}

    assert metrics[HUBSPOT_ID].citation_share.numerator == 1
    assert metrics[SALESFORCE_ID].citation_share.numerator == 0


def test_competitive_win_rate_deduplicates_absolute_and_direct_relation() -> None:
    result = MetricsCalculator().calculate(
        [
            _input(
                4501,
                _document(
                    1,
                    [HUBSPOT_ID, SALESFORCE_ID],
                    positions={HUBSPOT_ID: 1, SALESFORCE_ID: 2},
                    relations=[(HUBSPOT_ID, SALESFORCE_ID)],
                ),
            )
        ]
    )
    metrics = {entity.entity_id: entity for entity in result.entities}

    assert metrics[HUBSPOT_ID].competitive_win_rate.wins == 1
    assert metrics[HUBSPOT_ID].competitive_win_rate.losses == 0
    assert metrics[HUBSPOT_ID].competitive_win_rate.comparisons == 1
    assert metrics[HUBSPOT_ID].competitive_win_rate.value == 1.0
    assert metrics[SALESFORCE_ID].competitive_win_rate.value == 0.0


def test_competitive_win_rate_uses_direct_relations_without_transitivity() -> None:
    result = MetricsCalculator().calculate(
        [
            _input(
                4601,
                _document(
                    1,
                    [HUBSPOT_ID, SALESFORCE_ID, PIPEDRIVE_ID],
                    relations=[
                        (HUBSPOT_ID, SALESFORCE_ID),
                        (SALESFORCE_ID, PIPEDRIVE_ID),
                    ],
                ),
            )
        ]
    )
    metrics = {entity.entity_id: entity for entity in result.entities}

    assert metrics[HUBSPOT_ID].competitive_win_rate.comparisons == 1
    assert metrics[SALESFORCE_ID].competitive_win_rate.comparisons == 2
    assert metrics[PIPEDRIVE_ID].competitive_win_rate.comparisons == 1
    assert metrics[HUBSPOT_ID].competitive_win_rate.value == 1.0


def test_competitive_win_rate_preserves_three_wins_and_one_loss() -> None:
    documents = [
        _document(1, [HUBSPOT_ID, SALESFORCE_ID], relations=[(HUBSPOT_ID, SALESFORCE_ID)]),
        _document(2, [HUBSPOT_ID, SALESFORCE_ID], relations=[(SALESFORCE_ID, HUBSPOT_ID)]),
        _document(3, [HUBSPOT_ID, PIPEDRIVE_ID], relations=[(HUBSPOT_ID, PIPEDRIVE_ID)]),
        _document(4, [HUBSPOT_ID, PIPEDRIVE_ID], relations=[(HUBSPOT_ID, PIPEDRIVE_ID)]),
    ]
    result = MetricsCalculator().calculate(
        [_input(4650 + index, document) for index, document in enumerate(documents)]
    )
    hubspot = next(
        entity for entity in result.entities if entity.entity_id == HUBSPOT_ID
    )

    assert hubspot.competitive_win_rate.wins == 3
    assert hubspot.competitive_win_rate.losses == 1
    assert hubspot.competitive_win_rate.comparisons == 4
    assert hubspot.competitive_win_rate.value == 0.75


def test_competitive_win_rate_is_null_without_observable_comparisons() -> None:
    result = MetricsCalculator().calculate(
        [_input(4690, _document(1, [HUBSPOT_ID, SALESFORCE_ID]))]
    )

    assert result.entities[0].competitive_win_rate.comparisons == 0
    assert result.entities[0].competitive_win_rate.value is None


def test_metric_scope_rejects_duplicate_ids_and_scope_order_is_irrelevant() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        MetricScope(consolidated_analysis_ids=[_uuid(1), _uuid(2), _uuid(1)])

    first = _input(4701, _document(1, [HUBSPOT_ID]))
    second = _input(4702, _document(2, [SALESFORCE_ID]))
    forward = MetricsCalculator().calculate([first, second])
    reverse = MetricsCalculator().calculate([second, first])

    assert forward.scope_sha256 == reverse.scope_sha256
    assert forward.model_dump(mode="json") == reverse.model_dump(mode="json")


def test_metric_values_must_match_their_formulas() -> None:
    with pytest.raises(ValueError, match="numerator divided"):
        MetricValue(numerator=1, denominator=2, value=0.99)

    with pytest.raises(ValueError, match="wins divided"):
        CompetitiveWinRate(wins=1, losses=1, comparisons=2, value=0.99)


def test_metric_snapshot_scope_hash_must_match_its_identity() -> None:
    references = [
        AnalysisComponentReference(
            analysis_id=_uuid(4810),
            analysis_type="consolidated_probe",
            document_sha256="a" * 64,
        )
    ]
    valid_scope_hash = scope_sha256(
        references,
        calculator="visibility-metrics",
        calculator_version="1.0.0",
        schema_version="1.0",
    )
    payload = MetricSnapshot(
        metric_set="visibility",
        schema_version="1.0",
        calculator="visibility-metrics",
        calculator_version="1.0.0",
        scope_sha256=valid_scope_hash,
        consolidated_analyses=references,
        coverage=MetricCoverage(
            selected_probe_count=0,
            eligible_probe_count=0,
            excluded_probe_count=0,
            exclusions=MetricExclusions(),
        ),
        entities=[],
    ).model_dump(mode="json")
    payload["scope_sha256"] = "b" * 64

    with pytest.raises(ValueError, match="scope_sha256"):
        MetricSnapshot.model_validate(payload)


def test_same_run_with_two_consolidated_versions_is_rejected() -> None:
    first_document = _document(1, [HUBSPOT_ID])
    second_document = _document(1, [HUBSPOT_ID], language="en-US")

    with pytest.raises(MetricsCalculationError, match="run_id"):
        MetricsCalculator().calculate(
            [_input(4801, first_document), _input(4802, second_document)]
        )


class _SnapshotStore:
    def __init__(self) -> None:
        self.snapshot = None

    def save(self, snapshot: Any) -> UUID:
        self.snapshot = snapshot
        return _uuid(9999)


def test_service_resolves_exact_sources_and_persists_snapshot() -> None:
    source = _input(4901, _document(1, [HUBSPOT_ID]))
    store = MemoryAnalysisStore([source])
    snapshots = _SnapshotStore()
    service = MetricsService(store, snapshots)

    scope = MetricScope(consolidated_analysis_ids=[source.reference.analysis_id])
    snapshot_id = service.calculate_and_persist(scope)

    assert snapshot_id == _uuid(9999)
    assert snapshots.snapshot is not None
    assert snapshots.snapshot.consolidated_analyses[0].analysis_id == (
        source.reference.analysis_id
    )


def test_service_rejects_missing_and_wrong_type_sources() -> None:
    source = _input(5001, _document(1, [HUBSPOT_ID]))
    store = MemoryAnalysisStore([source])
    service = MetricsService(store)

    with pytest.raises(MetricSourceNotFound):
        service.calculate(MetricScope(consolidated_analysis_ids=[_uuid(5002)]))

    persisted = store.documents[source.reference.analysis_id]
    store.documents[source.reference.analysis_id] = persisted.__class__(
        **{
            **persisted.__dict__,
            "analysis_type": "recommendation",
        }
    )
    with pytest.raises(MetricSourceInvalid):
        service.calculate(
            MetricScope(
                consolidated_analysis_ids=[source.reference.analysis_id]
            )
        )
