from __future__ import annotations

import os

import psycopg
import pytest
from fastapi.testclient import TestClient
from run_api_test_data import HUBSPOT_ID, SALESFORCE_ID, run_fixture

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.metrics.calculator import (
    ConsolidatedMetricInput,
    MetricsCalculator,
)
from agent_visibility_analysis.metrics.repository import MetricSnapshotRepository
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    ConsolidatedProbeAnalysis,
)
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)


def _database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_overview_reads_names_and_metrics_from_persisted_postgres_scope() -> None:
    dsn = _database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    fixture = run_fixture(87_001)
    consolidated = ConsolidatedProbeAnalysis.model_validate(
        fixture.consolidated.document
    )
    analysis_repository = ProbeAnalysisRepository(connect)
    consolidated_id = analysis_repository.save(
        "consolidated_probe",
        consolidated,
    )
    persisted = analysis_repository.find(consolidated_id)
    assert persisted is not None
    metric_snapshot = MetricsCalculator().calculate(
        [
            ConsolidatedMetricInput(
                reference=AnalysisComponentReference(
                    analysis_id=consolidated_id,
                    analysis_type="consolidated_probe",
                    document_sha256=persisted.document_sha256,
                ),
                document=consolidated,
            )
        ]
    )
    snapshot_id = MetricSnapshotRepository(connect).save(metric_snapshot)
    settings = ApiSettings(
        ANALYSIS_DATABASE_URL=dsn,
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=2,
    )

    with TestClient(create_app(settings=settings)) as client:
        response = client.get(
            f"/api/v1/metric-snapshots/{snapshot_id}/overview"
        )

    assert response.status_code == 200
    entities = {
        item["entity_id"]: item for item in response.json()["entities"]
    }
    assert entities[str(HUBSPOT_ID)]["canonical_name"] == "HubSpot"
    assert entities[str(SALESFORCE_ID)]["recommendation_share"] == {
        "numerator": 1,
        "denominator": 1,
        "value": 1.0,
    }




