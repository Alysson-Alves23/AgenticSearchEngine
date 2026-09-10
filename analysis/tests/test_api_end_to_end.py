from __future__ import annotations

from run_api_test_data import SALESFORCE_ID, run_fixture
from test_run_api import client_for_runs, repository_for_runs


def test_large_snapshot_evidence_projection_uses_constant_batch_reads() -> None:
    fixtures = [run_fixture(120_000 + index) for index in range(50)]
    repository, snapshot = repository_for_runs(fixtures)

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence",
            params={
                "entity_id": str(SALESFORCE_ID),
                "limit": 100,
            },
        )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 100
    assert response.json()["next_cursor"] is not None
    assert repository.find_many_calls == 2
    assert repository.normalization_batch_calls == 1
    assert repository.capture_batch_calls == 1


def test_api_error_taxonomy_is_consistent_across_read_resources() -> None:
    fixture = run_fixture(120_100)
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        invalid_request = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs?limit=0"
        )
        invalid_cursor = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence",
            params={"cursor": "invalid"},
        )
        missing_entity = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/entities/"
            "ffffffff-ffff-ffff-ffff-ffffffffffff"
        )
        missing_route = client.get("/internal/v1/analysis/not-a-resource")

    assert invalid_request.status_code == 422
    assert invalid_request.json()["error"]["code"] == (
        "request_validation_error"
    )
    assert invalid_cursor.status_code == 400
    assert invalid_cursor.json()["error"]["code"] == "invalid_cursor"
    assert missing_entity.status_code == 404
    assert missing_entity.json()["error"]["code"] == (
        "snapshot_entity_not_found"
    )
    assert missing_route.status_code == 404
    assert missing_route.json()["error"]["code"] == "route_not_found"


def test_product_composition_routes_are_not_exposed_by_analysis_service() -> None:
    fixture = run_fixture(120_101)
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        overview = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/overview"
        )
        brands = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/brands"
        )
        comparisons = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/comparisons"
        )

    assert overview.status_code == 404
    assert brands.status_code == 404
    assert comparisons.status_code == 404
