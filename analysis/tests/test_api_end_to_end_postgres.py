from __future__ import annotations

import os

import pytest
from api_postgres_test_data import persist_api_pipeline
from fastapi.testclient import TestClient
from run_api_test_data import HUBSPOT_ID, SALESFORCE_ID

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings


def _database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_persisted_semantic_pipeline_is_served_end_to_end_over_http() -> None:
    first = persist_api_pipeline(_database_url())
    repeated = persist_api_pipeline(_database_url())
    assert repeated.normalization_id == first.normalization_id
    assert repeated.atomic_ids == first.atomic_ids
    assert repeated.consolidated_id == first.consolidated_id
    assert repeated.snapshot_id == first.snapshot_id

    settings = ApiSettings(
        ANALYSIS_DATABASE_URL=first.database_url,
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=3,
    )
    prefix = f"/internal/v1/analysis/metric-snapshots/{first.snapshot_id}"
    with TestClient(create_app(settings=settings)) as client:
        live = client.get("/internal/v1/analysis/health/live")
        ready = client.get("/internal/v1/analysis/health/ready")
        history = client.get("/internal/v1/analysis/metric-snapshots?limit=100")
        snapshot = client.get(prefix)
        overview = client.get(f"{prefix}/overview")
        runs = client.get(f"{prefix}/runs")
        run = client.get(f"{prefix}/runs/{first.run_id}")
        brands = client.get(f"{prefix}/brands")
        brand = client.get(f"{prefix}/brands/{SALESFORCE_ID}")
        comparison = client.get(
            f"{prefix}/comparisons",
            params=[
                ("entity_id", str(HUBSPOT_ID)),
                ("entity_id", str(SALESFORCE_ID)),
            ],
        )
        evidence = client.get(f"{prefix}/evidence?limit=100")

    assert live.json() == ready.json() == {"status": "ok"}
    assert str(first.snapshot_id) in {
        item["id"] for item in history.json()["items"]
    }
    assert snapshot.status_code == 200
    assert snapshot.json()["consolidated_analyses"][0]["analysis_id"] == str(
        first.consolidated_id
    )
    assert overview.status_code == 200
    assert overview.json()["coverage"]["eligible_probe_count"] == 1
    assert runs.status_code == 200
    assert runs.json()["items"][0]["run_id"] == str(first.run_id)
    assert run.status_code == 200
    assert run.json()["normalization_id"] == str(first.normalization_id)
    assert run.json()["component_provenance"]["recommendation"][
        "analysis_id"
    ] == str(first.atomic_ids["recommendation"])
    assert brands.status_code == 200
    assert {item["canonical_name"] for item in brands.json()["items"]} == {
        "HubSpot",
        "Salesforce",
    }
    assert brand.status_code == 200
    assert brand.json()["recommendation_examples"][0]["run_id"] == str(
        first.run_id
    )
    assert comparison.status_code == 200
    assert comparison.json()["direct_ranking_observations"][0][
        "ahead_entity_id"
    ] == str(SALESFORCE_ID)
    assert evidence.status_code == 200
    assert {item["evidence_type"] for item in evidence.json()["items"]} == {
        "recommendation",
        "perception",
        "ranking",
        "ranking_relation",
        "citation",
    }


