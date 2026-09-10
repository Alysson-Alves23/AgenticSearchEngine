from __future__ import annotations

from api_test_data import (
    MemoryAnalysisReadRepository,
    persisted_consolidated,
    persisted_snapshot,
    uuid_from_int,
)
from fastapi.testclient import TestClient
from run_api_test_data import (
    HUBSPOT_ID,
    PIPEDRIVE_ID,
    SALESFORCE_ID,
    run_fixture,
)
from test_api_foundation import FakeDatabase, settings

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.run_query_service import RunQueryService
from agent_visibility_analysis.api.snapshot_query_service import (
    SnapshotQueryService,
)
from agent_visibility_analysis.probe_analysis.model import (
    ConsolidatedProbeAnalysis,
)


def _client(
    repository: MemoryAnalysisReadRepository,
) -> TestClient:
    snapshot_query_service = SnapshotQueryService(repository)
    run_query_service = RunQueryService(snapshot_query_service, repository)
    return TestClient(
        create_app(
            settings=settings(),
            database=FakeDatabase(),
            snapshot_query_service=snapshot_query_service,
            run_query_service=run_query_service,
        ),
        raise_server_exceptions=False,
    )


def _repository_for_fixture(run_number: int, *, third: bool = False):
    fixture = run_fixture(run_number, include_pipedrive=third)
    repository = MemoryAnalysisReadRepository(
        [fixture.snapshot],
        [fixture.consolidated, *fixture.atomic],
        [fixture.normalization],
        [fixture.capture],
    )
    return fixture, repository


def test_brand_list_projects_snapshot_metrics_and_canonical_names() -> None:
    first = run_fixture(91_001)
    second = run_fixture(91_002)
    payload = second.consolidated.document.copy()
    payload["entities"] = [
        entity
        for entity in payload["entities"]
        if entity["entity_id"] == str(HUBSPOT_ID)
    ]
    payload["ranking_relations"] = []
    payload["citation_supports"] = []
    payload["citations"] = []
    hubspot_only = persisted_consolidated(
        910_029,
        ConsolidatedProbeAnalysis.model_validate(payload),
    )
    snapshot = persisted_snapshot(
        910_099,
        [first.consolidated, hubspot_only],
    )
    repository = MemoryAnalysisReadRepository(
        [snapshot],
        [first.consolidated, hubspot_only],
    )

    with _client(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/brands"
        )

    assert response.status_code == 200
    items = {item["entity_id"]: item for item in response.json()["items"]}
    assert items[str(HUBSPOT_ID)]["canonical_name"] == "HubSpot"
    assert items[str(HUBSPOT_ID)]["eligible_probe_count"] == 2
    assert items[str(SALESFORCE_ID)]["canonical_name"] == "Salesforce"
    assert items[str(SALESFORCE_ID)]["eligible_probe_count"] == 1
    assert items[str(SALESFORCE_ID)]["recommendation_share"] == {
        "numerator": 1,
        "denominator": 1,
        "value": 1.0,
    }


def test_entity_detail_returns_traceable_unclustered_observations() -> None:
    fixture, repository = _repository_for_fixture(92_001)

    with _client(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{fixture.snapshot_id}/brands/"
            f"{SALESFORCE_ID}"
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["entity"]["canonical_name"] == "Salesforce"
    assert payload["run_occurrences"][0]["run_id"] == str(fixture.capture.id)
    assert payload["run_occurrences"][0]["recommendation_decision"] == (
        "RECOMMENDED"
    )
    recommendation = payload["recommendation_examples"][0]
    assert recommendation["evidence"]["text"] == (
        "para este cenário eu escolheria Salesforce"
    )
    assert recommendation["source_analysis"] == {
        "analysis_id": str(fixture.atomic[1].id),
        "analysis_type": "recommendation",
        "document_sha256": fixture.atomic[1].document_sha256,
    }
    assert payload["perception_observations"] == []
    assert payload["ranking_observations"][0]["position"] == 1
    assert payload["ranking_relations"][0]["ahead_entity_id"] == str(
        SALESFORCE_ID
    )
    citation = payload["citation_support_observations"][0]
    assert citation["support_index"] == 0
    assert citation["source_indices"] == [0]
    assert citation["sources"][0]["url"] == (
        "https://example.test/salesforce"
    )
    assert repository.find_many_calls == 2
    assert repository.normalization_batch_calls == 1
    assert repository.capture_batch_calls == 1


def test_entity_detail_returns_perception_without_clustering() -> None:
    fixture, repository = _repository_for_fixture(92_002)

    with _client(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{fixture.snapshot_id}/brands/"
            f"{HUBSPOT_ID}"
        )

    perceptions = response.json()["perception_observations"]
    assert perceptions[0]["text"] == "popular"
    assert perceptions[0]["polarity"] == "NEUTRAL"
    assert "category" not in perceptions[0]


def test_brand_not_monitored_by_snapshot_is_404() -> None:
    fixture, repository = _repository_for_fixture(92_003)

    with _client(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{fixture.snapshot_id}/brands/"
            f"{uuid_from_int(999_999)}",
            headers={"X-Request-ID": "missing-brand"},
        )

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "snapshot_entity_not_found",
            "message": "Entity was not found in the metric snapshot",
            "request_id": "missing-brand",
        }
    }


def test_brand_list_rejects_inconsistent_canonical_names() -> None:
    first = run_fixture(92_004)
    second = run_fixture(92_005)
    payload = second.consolidated.document.copy()
    entities = list(payload["entities"])
    changed = dict(entities[0])
    changed["mention"] = {
        **changed["mention"],
        "canonical_name": "Hub Spot Inc.",
    }
    entities[0] = changed
    payload["entities"] = entities
    conflicting = persisted_consolidated(
        920_059,
        ConsolidatedProbeAnalysis.model_validate(payload),
    )
    snapshot = persisted_snapshot(
        920_099,
        [first.consolidated, conflicting],
    )
    repository = MemoryAnalysisReadRepository(
        [snapshot],
        [first.consolidated, conflicting],
    )

    with _client(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/brands"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"


def test_comparison_preserves_request_order_for_two_or_three_brands() -> None:
    fixture, repository = _repository_for_fixture(93_001, third=True)
    endpoint = f"/internal/v1/analysis/metric-snapshots/{fixture.snapshot_id}/comparisons"

    with _client(repository) as client:
        two = client.get(
            endpoint,
            params=[
                ("entity_id", str(SALESFORCE_ID)),
                ("entity_id", str(HUBSPOT_ID)),
            ],
        )
        three = client.get(
            endpoint,
            params=[
                ("entity_id", str(PIPEDRIVE_ID)),
                ("entity_id", str(HUBSPOT_ID)),
                ("entity_id", str(SALESFORCE_ID)),
            ],
        )

    assert two.status_code == three.status_code == 200
    assert [item["entity_id"] for item in two.json()["entities"]] == [
        str(SALESFORCE_ID),
        str(HUBSPOT_ID),
    ]
    assert two.json()["direct_ranking_observations"][0][
        "ahead_entity_id"
    ] == str(SALESFORCE_ID)
    assert [item["entity_id"] for item in three.json()["entities"]] == [
        str(PIPEDRIVE_ID),
        str(HUBSPOT_ID),
        str(SALESFORCE_ID),
    ]


def test_comparison_rejects_invalid_or_unmonitored_entity_selections() -> None:
    fixture, repository = _repository_for_fixture(93_002)
    endpoint = f"/internal/v1/analysis/metric-snapshots/{fixture.snapshot_id}/comparisons"

    with _client(repository) as client:
        too_few = client.get(
            endpoint,
            params={"entity_id": str(HUBSPOT_ID)},
        )
        duplicate = client.get(
            endpoint,
            params=[
                ("entity_id", str(HUBSPOT_ID)),
                ("entity_id", str(HUBSPOT_ID)),
            ],
        )
        unmonitored = client.get(
            endpoint,
            params=[
                ("entity_id", str(HUBSPOT_ID)),
                ("entity_id", str(uuid_from_int(999_999))),
            ],
        )

    assert too_few.status_code == 422
    assert duplicate.status_code == 400
    assert duplicate.json()["error"]["code"] == (
        "invalid_comparison_selection"
    )
    assert unmonitored.status_code == 404
    assert unmonitored.json()["error"]["code"] == "snapshot_entity_not_found"



