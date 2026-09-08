from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from api_test_data import persisted_consolidated, persisted_snapshot, uuid_from_int

from agent_visibility_analysis.api.read_repository import (
    CaptureRunRead,
    PersistedNormalizationRead,
)
from agent_visibility_analysis.metrics.model import canonical_document_sha256
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.normalization.model import (
    NormalizationProvenance,
    NormalizationStatus,
    NormalizedProbe,
    NormalizedResponse,
    NormalizedSearch,
    NormalizedTarget,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationAttributionAnalysis,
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
    MentionSpan,
    PerceptionAnalysis,
    PerceptionEvidence,
    PerceptionPolarity,
    ProbeAnalysis,
    RankingAnalysis,
    RankingEvidence,
    RankingRelation,
    RecommendationAnalysis,
    RecommendationDecision,
    RecommendationEvidence,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.repository import (
    AnalysisDocument,
    PersistedProbeAnalysis,
)

HUBSPOT_ID = uuid_from_int(70_001)
SALESFORCE_ID = uuid_from_int(70_002)
PIPEDRIVE_ID = uuid_from_int(70_003)
RESPONSE_TEXT = (
    "HubSpot é popular, mas para este cenário eu escolheria Salesforce."
)


@dataclass(frozen=True)
class RunFixture:
    snapshot_id: UUID
    snapshot: PersistedMetricSnapshot
    consolidated: PersistedProbeAnalysis
    atomic: tuple[PersistedProbeAnalysis, ...]
    normalization: PersistedNormalizationRead
    capture: CaptureRunRead


def _persisted_atomic(
    analysis_id: UUID,
    document: AnalysisDocument,
) -> PersistedProbeAnalysis:
    document_sha256 = canonical_document_sha256(document)
    return PersistedProbeAnalysis(
        id=analysis_id,
        run_id=document.run_id,
        normalization_id=document.normalization_id,
        analysis_type=document.ANALYSIS_TYPE,
        schema_version=document.schema_version,
        normalization_status=document.normalization_status.value,
        analyzer=document.analyzer,
        analyzer_version=document.analyzer_version,
        judge=getattr(document, "judge", None),
        judge_version=getattr(document, "judge_version", None),
        provider=getattr(document, "provider", None),
        requested_model=getattr(document, "requested_model", None),
        reported_model=getattr(document, "reported_model", None),
        prompt_version=getattr(document, "prompt_version", None),
        execution_key=f"execution-{analysis_id}",
        document=document.model_dump(mode="json"),
        document_sha256=document_sha256,
        created_at=datetime(2026, 2, 1, tzinfo=UTC),
    )


def _reference(persisted: PersistedProbeAnalysis) -> AnalysisComponentReference:
    return AnalysisComponentReference(
        analysis_id=persisted.id,
        analysis_type=persisted.analysis_type,
        document_sha256=persisted.document_sha256,
    )


def run_fixture(
    run_number: int = 80_001,
    *,
    status: NormalizationStatus = NormalizationStatus.NORMALIZED,
    query: str = "Qual CRM devo escolher?",
    run_id_override: UUID | None = None,
    normalization_id_override: UUID | None = None,
    include_pipedrive: bool = False,
) -> RunFixture:
    run_id = run_id_override or uuid_from_int(run_number)
    normalization_id = normalization_id_override or uuid_from_int(
        90_000 + run_number
    )
    text_available = status is NormalizationStatus.NORMALIZED
    response_text = RESPONSE_TEXT if text_available else None
    hubspot_start = RESPONSE_TEXT.index("HubSpot")
    salesforce_start = RESPONSE_TEXT.index("Salesforce")
    recommendation_text = "para este cenário eu escolheria Salesforce"
    recommendation_start = RESPONSE_TEXT.index(recommendation_text)
    ranking_text = "escolheria Salesforce"
    ranking_start = RESPONSE_TEXT.index(ranking_text)

    mentions = [
        EntityMention(
            entity_id=HUBSPOT_ID,
            canonical_name="HubSpot",
            mentioned=text_available,
            mentions=(
                [
                    MentionSpan(
                        start=hubspot_start,
                        end=hubspot_start + len("HubSpot"),
                        text="HubSpot",
                    )
                ]
                if text_available
                else []
            ),
        ),
        EntityMention(
            entity_id=SALESFORCE_ID,
            canonical_name="Salesforce",
            mentioned=text_available,
            mentions=(
                [
                    MentionSpan(
                        start=salesforce_start,
                        end=salesforce_start + len("Salesforce"),
                        text="Salesforce",
                    )
                ]
                if text_available
                else []
            ),
        ),
    ]
    recommendations = [
        EntityRecommendation(
            entity_id=HUBSPOT_ID,
            decision=RecommendationDecision.NEUTRAL,
            strength=RecommendationStrength.NONE,
            explicitly_recommended=False,
            explicitly_discouraged=False,
            evidence=[],
        ),
        EntityRecommendation(
            entity_id=SALESFORCE_ID,
            decision=(
                RecommendationDecision.RECOMMENDED
                if text_available
                else RecommendationDecision.NEUTRAL
            ),
            strength=(
                RecommendationStrength.PRIMARY
                if text_available
                else RecommendationStrength.NONE
            ),
            explicitly_recommended=text_available,
            explicitly_discouraged=False,
            evidence=(
                [
                    RecommendationEvidence(
                        start=recommendation_start,
                        end=recommendation_start + len(recommendation_text),
                        text=recommendation_text,
                    )
                ]
                if text_available
                else []
            ),
        ),
    ]
    perceptions = [
        EntityPerception(
            entity_id=HUBSPOT_ID,
            perceptions=(
                [
                    PerceptionEvidence(
                        start=RESPONSE_TEXT.index("popular"),
                        end=RESPONSE_TEXT.index("popular") + len("popular"),
                        text="popular",
                        polarity=PerceptionPolarity.NEUTRAL,
                    )
                ]
                if text_available
                else []
            ),
        ),
        EntityPerception(entity_id=SALESFORCE_ID, perceptions=[]),
    ]
    rankings = [
        EntityRanking(
            entity_id=HUBSPOT_ID,
            position=None,
            explicitly_ranked=False,
            evidence=[],
        ),
        EntityRanking(
            entity_id=SALESFORCE_ID,
            position=1 if text_available else None,
            explicitly_ranked=text_available,
            evidence=(
                [
                    RankingEvidence(
                        start=ranking_start,
                        end=ranking_start + len(ranking_text),
                        text=ranking_text,
                    )
                ]
                if text_available
                else []
            ),
        ),
    ]
    if include_pipedrive:
        mentions.append(
            EntityMention(
                entity_id=PIPEDRIVE_ID,
                canonical_name="Pipedrive",
                mentioned=False,
                mentions=[],
            )
        )
        recommendations.append(
            EntityRecommendation(
                entity_id=PIPEDRIVE_ID,
                decision=RecommendationDecision.NEUTRAL,
                strength=RecommendationStrength.NONE,
                explicitly_recommended=False,
                explicitly_discouraged=False,
                evidence=[],
            )
        )
        perceptions.append(
            EntityPerception(entity_id=PIPEDRIVE_ID, perceptions=[])
        )
        rankings.append(
            EntityRanking(
                entity_id=PIPEDRIVE_ID,
                position=None,
                explicitly_ranked=False,
                evidence=[],
            )
        )
    relations = (
        [
            RankingRelation(
                ahead_entity_id=SALESFORCE_ID,
                behind_entity_id=HUBSPOT_ID,
                evidence=[
                    RankingEvidence(
                        start=ranking_start,
                        end=ranking_start + len(ranking_text),
                        text=ranking_text,
                    )
                ],
            )
        ]
        if text_available
        else []
    )
    citations = (
        [
            CitationSourceObservation(
                source_index=0,
                url="https://example.test/salesforce",
                title="Salesforce source",
            )
        ]
        if text_available
        else []
    )
    supports = (
        [
            CitationSupportAttribution(
                support_index=0,
                source_indices=[0],
                localization_status=(
                    CitationSupportLocalizationStatus.PROVIDED_SPAN
                ),
                start=salesforce_start,
                end=salesforce_start + len("Salesforce"),
                text="Salesforce",
                entity_ids=[SALESFORCE_ID],
            )
        ]
        if text_available
        else []
    )

    common: dict[str, Any] = {
        "run_id": run_id,
        "normalization_id": normalization_id,
        "schema_version": "1.0",
        "normalization_status": status,
        "language": "pt-BR",
        "text_available": text_available,
    }
    mention_document = ProbeAnalysis(
        **common,
        analyzer="entity-mention",
        analyzer_version="1.0.0",
        entities=mentions,
    )
    judge_common: dict[str, Any] = {
        **common,
        "judge": "semantic-judge",
        "judge_version": "1.0.0",
        "provider": "gemini",
        "requested_model": "gemini-test-model",
        "reported_model": (
            "gemini-reported-model" if text_available else None
        ),
    }
    recommendation_document = RecommendationAnalysis(
        **judge_common,
        analyzer="recommendation",
        analyzer_version="1.0.0",
        prompt_version="recommendation-prompt-1.0.0",
        entities=recommendations,
    )
    perception_document = PerceptionAnalysis(
        **judge_common,
        analyzer="perception",
        analyzer_version="1.0.0",
        prompt_version="perception-prompt-1.0.0",
        entities=perceptions,
    )
    ranking_document = RankingAnalysis(
        **judge_common,
        analyzer="ranking",
        analyzer_version="1.0.0",
        prompt_version="ranking-prompt-1.0.0",
        entities=rankings,
        relations=relations,
    )
    citation_document = CitationAttributionAnalysis(
        **common,
        analyzer="citation-attribution",
        analyzer_version="1.0.0",
        citations=citations,
        supports=supports,
    )
    atomic_documents: tuple[AnalysisDocument, ...] = (
        mention_document,
        recommendation_document,
        perception_document,
        ranking_document,
        citation_document,
    )
    atomic = tuple(
        _persisted_atomic(uuid_from_int(run_number * 10 + index), document)
        for index, document in enumerate(atomic_documents, start=1)
    )
    consolidated_entities = [
        ConsolidatedEntityObservation(
            entity_id=mention.entity_id,
            mention=mention,
            recommendation=recommendations[index],
            perception=perceptions[index],
            ranking=rankings[index],
            citation_support_indices=([0] if index == 1 and text_available else []),
        )
        for index, mention in enumerate(mentions)
    ]
    consolidated_document = ConsolidatedProbeAnalysis(
        **common,
        analyzer="consolidated-probe",
        analyzer_version="1.0.0",
        sources=ConsolidatedProbeSources(
            entity_mention=_reference(atomic[0]),
            recommendation=_reference(atomic[1]),
            perception=_reference(atomic[2]),
            ranking=_reference(atomic[3]),
            citation_attribution=_reference(atomic[4]),
        ),
        entities=consolidated_entities,
        ranking_relations=relations,
        citations=citations,
        citation_supports=supports,
    )
    consolidated = persisted_consolidated(
        run_number * 10 + 9,
        consolidated_document,
    )
    normalization_document = NormalizedProbe(
        schema_version="1.0",
        run_id=run_id,
        status=status,
        target=NormalizedTarget(
            provider="gemini",
            surface="generate-content",
            requested_model="gemini-test-model",
            reported_model=(
                "gemini-reported-model" if text_available else None
            ),
        ),
        response=(
            NormalizedResponse(text=response_text)
            if response_text is not None
            else None
        ),
        citations=[],
        citation_supports=[],
        search=NormalizedSearch(observed=False),
        provenance=NormalizationProvenance(
            response_artifact_id=(
                uuid_from_int(run_number * 100 + 1) if text_available else None
            ),
            response_sha256=("a" * 64 if text_available else None),
            normalizer="gemini-generate-content",
            normalizer_version="1.0.0",
        ),
    )
    normalization = PersistedNormalizationRead(
        id=normalization_id,
        run_id=run_id,
        status=status.value,
        schema_version=normalization_document.schema_version,
        normalizer=normalization_document.provenance.normalizer,
        normalizer_version=normalization_document.provenance.normalizer_version,
        input_artifact_id=(
            normalization_document.provenance.response_artifact_id
        ),
        input_sha256=normalization_document.provenance.response_sha256,
        document=normalization_document.model_dump(mode="json"),
        document_sha256=canonical_document_sha256(normalization_document),
        created_at=datetime(2026, 2, 1, tzinfo=UTC),
    )
    capture = CaptureRunRead(
        id=run_id,
        outcome="RESPONSE" if text_available else "NO_RESPONSE",
        http_status=200 if text_available else None,
        started_at=datetime(2026, 2, 1, tzinfo=UTC),
        finished_at=datetime(2026, 2, 1, tzinfo=UTC)
        + timedelta(seconds=1),
        elapsed_ms=1000,
        query=query,
        provider="gemini",
        surface="generate-content",
        requested_model="gemini-test-model",
        reported_model=("gemini-reported-model" if text_available else None),
        record_sha256="f" * 64,
        created_at=datetime(2026, 2, 1, tzinfo=UTC)
        + timedelta(seconds=run_number % 100),
    )
    snapshot = persisted_snapshot(run_number * 10 + 8, [consolidated])
    return RunFixture(
        snapshot_id=snapshot.id,
        snapshot=snapshot,
        consolidated=consolidated,
        atomic=atomic,
        normalization=normalization,
        capture=capture,
    )
