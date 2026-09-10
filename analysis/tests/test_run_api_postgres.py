from __future__ import annotations

import os
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from run_api_test_data import (
    HUBSPOT_ID,
    RESPONSE_TEXT,
    SALESFORCE_ID,
    run_fixture,
)

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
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


def database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_run_api_reads_capture_normalization_and_atomic_sources_from_postgres() -> None:
    dsn = database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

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
    settings = ApiSettings(
        ANALYSIS_DATABASE_URL=dsn,
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=2,
    )

    with TestClient(create_app(settings=settings)) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_id}/runs/{run_id}"
        )
        brands = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_id}/brands"
        )
        brand_detail = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_id}/brands/{SALESFORCE_ID}"
        )
        comparison = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_id}/comparisons",
            params=[
                ("entity_id", str(HUBSPOT_ID)),
                ("entity_id", str(SALESFORCE_ID)),
            ],
        )
        evidence = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_id}/evidence",
            params={"entity_id": str(SALESFORCE_ID), "limit": 100},
        )

    assert response.status_code == 200
    assert response.json()["query"] == "Qual CRM devo escolher?"
    assert response.json()["normalization"]["response"]["text"] == (
        RESPONSE_TEXT
    )
    assert response.json()["recommendations"][1]["decision"] == "RECOMMENDED"
    assert response.json()["component_provenance"]["ranking"][
        "analysis_id"
    ] == str(atomic_ids["ranking"])
    assert brands.status_code == 200
    assert {item["canonical_name"] for item in brands.json()["items"]} == {
        "HubSpot",
        "Salesforce",
    }
    assert brand_detail.status_code == 200
    assert brand_detail.json()["recommendation_examples"][0][
        "source_analysis"
    ]["analysis_id"] == str(atomic_ids["recommendation"])
    assert comparison.status_code == 200
    assert comparison.json()["direct_ranking_observations"][0][
        "ahead_entity_id"
    ] == str(SALESFORCE_ID)
    assert evidence.status_code == 200
    assert {
        item["evidence_type"] for item in evidence.json()["items"]
    } == {
        "recommendation",
        "ranking",
        "ranking_relation",
        "citation",
    }


