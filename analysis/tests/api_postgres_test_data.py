from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import psycopg
import pytest
from run_api_test_data import RESPONSE_TEXT, run_fixture

from agent_visibility_analysis.metrics.calculator import (
    ConsolidatedMetricInput,
    MetricsCalculator,
)
from agent_visibility_analysis.metrics.repository import MetricSnapshotRepository
from agent_visibility_analysis.normalization.capture_repository import (
    CaptureEvidenceRepository,
)
from agent_visibility_analysis.normalization.repository import (
    NormalizationRepository,
)
from agent_visibility_analysis.normalization.use_case import (
    ProbeNormalizationUseCase,
)
from agent_visibility_analysis.probe_analysis.consolidated import (
    ConsolidatedProbeService,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationAttributionAnalysis,
    ConsolidatedProbeAnalysis,
    ConsolidatedProbeSelection,
    PerceptionAnalysis,
    ProbeAnalysis,
    RankingAnalysis,
    RecommendationAnalysis,
)
from agent_visibility_analysis.probe_analysis.repository import (
    AnalysisDocument,
    ProbeAnalysisRepository,
)

MODEL_BY_TYPE: dict[str, type[AnalysisDocument]] = {
    "entity_mention": ProbeAnalysis,
    "recommendation": RecommendationAnalysis,
    "perception": PerceptionAnalysis,
    "ranking": RankingAnalysis,
    "citation_attribution": CitationAttributionAnalysis,
}


@dataclass(frozen=True)
class PersistedApiPipeline:
    database_url: str
    run_id: UUID
    normalization_id: UUID
    atomic_ids: dict[str, UUID]
    consolidated_id: UUID
    snapshot_id: UUID


def persist_api_pipeline(database_url: str) -> PersistedApiPipeline:
    def connect() -> psycopg.Connection:
        return psycopg.connect(database_url)

    with connect() as connection:
        row = connection.execute(
            """
            SELECT id
            FROM public.probe_runs
            WHERE record #>> '{snapshot,target,provider}' = 'gemini'
              AND convert_from(
                    (SELECT body FROM public.probe_artifacts
                     WHERE id = probe_runs.response_artifact_id),
                    'UTF8'
                  ) LIKE %s
            ORDER BY created_at, id
            LIMIT 1
            """,
            (f"%{RESPONSE_TEXT}%",),
        ).fetchone()
    if row is None:
        pytest.fail("PostgreSQL Capture fixture is missing")
    run_id: UUID = row[0]

    normalization_repository = NormalizationRepository(connect)
    use_case = ProbeNormalizationUseCase(
        CaptureEvidenceRepository(connect),
        normalization_repository,
    )
    normalized = use_case.normalize_run(run_id)
    normalization_id = normalization_repository.save(normalized)
    fixture = run_fixture(
        run_id_override=run_id,
        normalization_id_override=normalization_id,
    )

    analysis_repository = ProbeAnalysisRepository(connect)
    atomic_ids: dict[str, UUID] = {}
    for persisted in fixture.atomic:
        model_type = MODEL_BY_TYPE[persisted.analysis_type]
        document = model_type.model_validate(persisted.document)
        atomic_ids[persisted.analysis_type] = analysis_repository.save(
            persisted.analysis_type,
            document,
        )
    consolidated_id = ConsolidatedProbeService(
        analysis_repository
    ).consolidate_and_persist(
        ConsolidatedProbeSelection(
            entity_mention_analysis_id=atomic_ids["entity_mention"],
            recommendation_analysis_id=atomic_ids["recommendation"],
            perception_analysis_id=atomic_ids["perception"],
            ranking_analysis_id=atomic_ids["ranking"],
            citation_attribution_analysis_id=atomic_ids[
                "citation_attribution"
            ],
        )
    )
    persisted_consolidated = analysis_repository.find(consolidated_id)
    assert persisted_consolidated is not None
    consolidated = ConsolidatedProbeAnalysis.model_validate(
        persisted_consolidated.document
    )
    snapshot = MetricsCalculator().calculate(
        [
            ConsolidatedMetricInput(
                reference=AnalysisComponentReference(
                    analysis_id=consolidated_id,
                    analysis_type="consolidated_probe",
                    document_sha256=persisted_consolidated.document_sha256,
                ),
                document=consolidated,
            )
        ]
    )
    snapshot_id = MetricSnapshotRepository(connect).save(snapshot)
    return PersistedApiPipeline(
        database_url=database_url,
        run_id=run_id,
        normalization_id=normalization_id,
        atomic_ids=atomic_ids,
        consolidated_id=consolidated_id,
        snapshot_id=snapshot_id,
    )


__all__ = ["PersistedApiPipeline", "persist_api_pipeline"]
