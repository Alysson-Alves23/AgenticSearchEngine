from __future__ import annotations

from dataclasses import replace

from api_test_data import (
    MemoryAnalysisReadRepository,
    persisted_consolidated,
    persisted_snapshot,
    uuid_from_int,
)
from fastapi.testclient import TestClient
from run_api_test_data import HUBSPOT_ID, SALESFORCE_ID, run_fixture
from test_api_foundation import FakeDatabase, settings

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.snapshot_query_service import (
    SnapshotQueryService,
)
from agent_visibility_analysis.metrics.model import (
    MetricSnapshot,
    canonical_document_sha256,
)
from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.model import (
    ConsolidatedProbeAnalysis,
)


def _client(
    repository: MemoryAnalysisReadRepository,
) -> TestClient:
    snapshot_query_service = SnapshotQueryService(repository)
    return TestClient(
        create_app(
            settings=settings(),
            database=FakeDatabase(),
            snapshot_query_service=snapshot_query_service,
        ),
        raise_server_exceptions=False,
    )


def test_overview_projects_persisted_coverage_names_and_metric_ratios() -> None:
    first = run_fixture(81_001)
    second = run_fixture(81_002)
    snapshot = persisted_snapshot(
        81_999,
        [first.consolidated, second.consolidated],
    )
    repository = MemoryAnalysisReadRepository(
        [snapshot],
        [first.consolidated, second.consolidated],
    )

    with _client(repository) as client:
        response = client.get(
            f"/api/v1/metric-snapshots/{snapshot.id}/overview"
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["snapshot"]["id"] == str(snapshot.id)
    assert payload["snapshot"]["document_sha256"] == snapshot.document_sha256
    assert payload["coverage"] == {
        "selected_probe_count": 2,
        "eligible_probe_count": 2,
        "excluded_probe_count": 0,
        "exclusions": {
            "no_response": 0,
            "parse_error": 0,
            "unsupported": 0,
            "text_unavailable": 0,
        },
    }
    entities = {item["entity_id"]: item for item in payload["entities"]}
    assert entities[str(HUBSPOT_ID)]["canonical_name"] == "HubSpot"
    assert entities[str(HUBSPOT_ID)]["mention_share"] == {
        "numerator": 2,
        "denominator": 2,
        "value": 1.0,
    }
    assert entities[str(HUBSPOT_ID)]["recommendation_share"] == {
        "numerator": 0,
        "denominator": 2,
        "value": 0.0,
    }
    assert entities[str(SALESFORCE_ID)]["canonical_name"] == "Salesforce"
    assert entities[str(SALESFORCE_ID)]["top_1_share"] == {
        "numerator": 2,
        "denominator": 2,
        "value": 1.0,
    }
    assert entities[str(SALESFORCE_ID)]["competitive_win_rate"] == {
        "wins": 2,
        "losses": 0,
        "comparisons": 2,
        "value": 1.0,
    }


def test_overview_rejects_conflicting_canonical_names() -> None:
    first = run_fixture(82_001)
    second = run_fixture(82_002)
    payload = second.consolidated.document.copy()
    entities = list(payload["entities"])
    changed = dict(entities[0])
    mention = dict(changed["mention"])
    mention["canonical_name"] = "Hub Spot Inc."
    changed["mention"] = mention
    entities[0] = changed
    payload["entities"] = entities
    conflicting_document = ConsolidatedProbeAnalysis.model_validate(payload)
    conflicting = persisted_consolidated(82_029, conflicting_document)
    snapshot = persisted_snapshot(
        82_999,
        [first.consolidated, conflicting],
    )
    repository = MemoryAnalysisReadRepository(
        [snapshot],
        [first.consolidated, conflicting],
    )

    with _client(repository) as client:
        response = client.get(
            f"/api/v1/metric-snapshots/{snapshot.id}/overview"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"


def test_overview_supports_an_empty_snapshot_scope() -> None:
    snapshot = persisted_snapshot(83_999, [])
    repository = MemoryAnalysisReadRepository([snapshot], [])

    with _client(repository) as client:
        response = client.get(
            f"/api/v1/metric-snapshots/{snapshot.id}/overview"
        )

    assert response.status_code == 200
    assert response.json()["coverage"]["selected_probe_count"] == 0
    assert response.json()["entities"] == []


def test_overview_preserves_exclusion_accounting_from_snapshot() -> None:
    eligible = run_fixture(84_001)
    excluded = run_fixture(
        84_002,
        status=NormalizationStatus.NO_RESPONSE,
    )
    snapshot = persisted_snapshot(
        84_999,
        [eligible.consolidated, excluded.consolidated],
    )
    repository = MemoryAnalysisReadRepository(
        [snapshot],
        [eligible.consolidated, excluded.consolidated],
    )

    with _client(repository) as client:
        response = client.get(
            f"/api/v1/metric-snapshots/{snapshot.id}/overview"
        )

    coverage = response.json()["coverage"]
    assert coverage["selected_probe_count"] == 2
    assert coverage["eligible_probe_count"] == 1
    assert coverage["excluded_probe_count"] == 1
    assert coverage["exclusions"]["no_response"] == 1


def test_overview_is_deterministic_for_the_same_persisted_snapshot() -> None:
    fixture = run_fixture(85_001)
    repository = MemoryAnalysisReadRepository(
        [fixture.snapshot],
        [fixture.consolidated],
    )

    with _client(repository) as client:
        first = client.get(
            f"/api/v1/metric-snapshots/{fixture.snapshot_id}/overview"
        )
        second = client.get(
            f"/api/v1/metric-snapshots/{fixture.snapshot_id}/overview"
        )

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()


def test_overview_rejects_metric_entity_without_a_scope_name() -> None:
    fixture = run_fixture(86_001)
    document = dict(fixture.snapshot.document)
    entities = list(document["entities"])
    entities[0] = {**entities[0], "entity_id": str(uuid_from_int(999_999))}
    document["entities"] = entities
    parsed = MetricSnapshot.model_validate(document)
    corrupted = replace(
        fixture.snapshot,
        document=document,
        document_sha256=canonical_document_sha256(parsed),
    )
    repository = MemoryAnalysisReadRepository(
        [corrupted],
        [fixture.consolidated],
    )

    with _client(repository) as client:
        response = client.get(
            f"/api/v1/metric-snapshots/{fixture.snapshot_id}/overview"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"






