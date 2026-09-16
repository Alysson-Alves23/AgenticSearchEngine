from __future__ import annotations

import os

import psycopg
import pytest
from api_test_data import consolidated_document
from fastapi.testclient import TestClient

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.metrics.calculator import (
    ConsolidatedMetricInput,
    MetricsCalculator,
)
from agent_visibility_analysis.metrics.repository import MetricSnapshotRepository
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
)
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)


def database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_snapshot_api_reads_exact_persisted_scope_from_postgres() -> None:
    dsn = database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    analysis_repository = ProbeAnalysisRepository(connect)
    snapshot_repository = MetricSnapshotRepository(connect)
    consolidated = consolidated_document(60_001)
    analysis_id = analysis_repository.save("consolidated_probe", consolidated)
    persisted = analysis_repository.find(analysis_id)
    assert persisted is not None
    snapshot = MetricsCalculator().calculate(
        [
            ConsolidatedMetricInput(
                reference=AnalysisComponentReference(
                    analysis_id=analysis_id,
                    analysis_type="consolidated_probe",
                    document_sha256=persisted.document_sha256,
                ),
                document=consolidated,
            )
        ]
    )
    snapshot_id = snapshot_repository.save(snapshot)
    settings = ApiSettings(
        ANALYSIS_DATABASE_URL=dsn,
        ANALYSIS_INTERNAL_TOKEN="postgres-read-token",
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=2,
    )

    with TestClient(
        create_app(settings=settings),
        headers={"Authorization": "Bearer postgres-read-token"},
    ) as client:
        detail = client.get(f"/internal/v1/analysis/metric-snapshots/{snapshot_id}")
        history = client.get("/internal/v1/analysis/metric-snapshots?limit=100")

    assert detail.status_code == 200
    assert detail.json()["id"] == str(snapshot_id)
    assert detail.json()["consolidated_analyses"] == [
        {
            "analysis_id": str(analysis_id),
            "analysis_type": "consolidated_probe",
            "document_sha256": persisted.document_sha256,
        }
    ]
    assert history.status_code == 200
    assert str(snapshot_id) in {
        item["id"] for item in history.json()["items"]
    }

