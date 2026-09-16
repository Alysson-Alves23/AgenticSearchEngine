from __future__ import annotations

from dataclasses import replace

import pytest
from api_test_data import (
    MemoryAnalysisReadRepository,
    persisted_snapshot,
    uuid_from_int,
)
from fastapi.testclient import TestClient
from run_api_test_data import (
    RESPONSE_TEXT,
    SALESFORCE_ID,
    RunFixture,
    run_fixture,
)
from test_api_foundation import AUTH_HEADERS, FakeDatabase, settings

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.run_query_service import RunQueryService
from agent_visibility_analysis.api.snapshot_query_service import (
    SnapshotQueryService,
)
from agent_visibility_analysis.metrics.model import canonical_document_sha256
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.normalization.model import (
    NormalizationStatus,
    NormalizedProbe,
    NormalizedResponse,
)


def repository_for_runs(
    fixtures: list[RunFixture],
) -> tuple[MemoryAnalysisReadRepository, PersistedMetricSnapshot]:
    snapshot = persisted_snapshot(
        990_001,
        [fixture.consolidated for fixture in fixtures],
    )
    repository = MemoryAnalysisReadRepository(
        [snapshot],
        [
            document
            for fixture in fixtures
            for document in (fixture.consolidated, *fixture.atomic)
        ],
        [fixture.normalization for fixture in fixtures],
        [fixture.capture for fixture in fixtures],
    )
    return repository, snapshot


def client_for_runs(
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
        headers=AUTH_HEADERS,
    )


def test_run_list_is_snapshot_scoped_batched_and_filterable() -> None:
    normalized = run_fixture(80_001)
    no_response = run_fixture(
        80_002,
        status=NormalizationStatus.NO_RESPONSE,
    )
    repository, snapshot = repository_for_runs([normalized, no_response])

    with client_for_runs(repository) as client:
        response = client.get(f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs")
        filtered = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs",
            params={
                "entity_id": str(SALESFORCE_ID),
                "recommendation_decision": "RECOMMENDED",
                "normalization_status": "NORMALIZED",
                "provider": "gemini",
                "model": "gemini-test-model",
            },
        )
        excluded = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs",
            params={"provider": "openai"},
        )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 2
    item = filtered.json()["items"][0]
    assert item["run_id"] == str(normalized.capture.id)
    assert item["query"] == "Qual CRM devo escolher?"
    assert item["entity_count"] == 2
    assert item["mention_count"] == 2
    assert item["recommended_count"] == 1
    assert item["ranking_observation_count"] == 2
    assert item["citation_support_count"] == 1
    assert excluded.json()["items"] == []
    assert repository.capture_batch_calls == 3
    assert repository.normalization_batch_calls == 3
    assert repository.find_many_calls == 3


def test_run_list_preserves_the_full_historical_query() -> None:
    query = "Qual CRM devo escolher? " + ("com evidências " * 20)
    fixture = run_fixture(query=query)
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs"
        )

    assert response.status_code == 200
    assert response.json()["items"][0]["query"] == query


def test_run_list_uses_deterministic_keyset_pagination() -> None:
    fixtures = [run_fixture(80_001 + index) for index in range(3)]
    repository, snapshot = repository_for_runs(fixtures)

    with client_for_runs(repository) as client:
        first = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs?limit=2"
        )
        second = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs",
            params={
                "limit": 2,
                "cursor": first.json()["next_cursor"],
            },
        )

    assert [item["run_id"] for item in first.json()["items"]] == [
        str(fixtures[2].capture.id),
        str(fixtures[1].capture.id),
    ]
    assert [item["run_id"] for item in second.json()["items"]] == [
        str(fixtures[0].capture.id)
    ]
    assert second.json()["next_cursor"] is None


def test_run_cursor_is_bound_to_snapshot_and_filters() -> None:
    fixtures = [run_fixture(81_001 + index) for index in range(3)]
    snapshot_a = persisted_snapshot(
        991_001,
        [fixtures[0].consolidated, fixtures[1].consolidated],
    )
    snapshot_b = persisted_snapshot(991_002, [fixtures[2].consolidated])
    repository = MemoryAnalysisReadRepository(
        [snapshot_a, snapshot_b],
        [
            document
            for fixture in fixtures
            for document in (fixture.consolidated, *fixture.atomic)
        ],
        [fixture.normalization for fixture in fixtures],
        [fixture.capture for fixture in fixtures],
    )

    with client_for_runs(repository) as client:
        first = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_a.id}/runs",
            params={"limit": 1},
        )
        cursor = first.json()["next_cursor"]
        other_snapshot = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_b.id}/runs",
            params={"limit": 1, "cursor": cursor},
        )
        other_filter = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot_a.id}/runs",
            params={"limit": 1, "cursor": cursor, "provider": "openai"},
        )

    assert first.status_code == 200
    assert cursor is not None
    assert other_snapshot.status_code == 400
    assert other_snapshot.json()["error"]["code"] == "invalid_cursor"
    assert other_filter.status_code == 400
    assert other_filter.json()["error"]["code"] == "invalid_cursor"


def test_run_list_rejects_cursor_from_another_resource() -> None:
    fixture = run_fixture()
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs",
            params={"cursor": "bm90LWEtcnVuLWN1cnNvcg"},
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


def test_run_detail_returns_exact_response_semantics_and_provenance() -> None:
    fixture = run_fixture()
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs/{fixture.capture.id}"
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["query"] == "Qual CRM devo escolher?"
    assert payload["normalization"]["response"]["text"] == RESPONSE_TEXT
    assert payload["provider"] == "gemini"
    assert payload["surface"] == "generate-content"
    assert payload["requested_model"] == "gemini-test-model"
    assert payload["reported_model"] == "gemini-reported-model"
    assert payload["mentions"][0]["mentions"][0] == {
        "start": 0,
        "end": 7,
        "text": "HubSpot",
    }
    assert payload["recommendations"][1]["decision"] == "RECOMMENDED"
    assert payload["perceptions"][0]["perceptions"][0]["text"] == "popular"
    assert payload["rankings"][1]["position"] == 1
    assert payload["ranking_relations"][0]["ahead_entity_id"] == str(
        SALESFORCE_ID
    )
    assert payload["citations"][0]["source_index"] == 0
    assert payload["citation_supports"][0]["entity_ids"] == [
        str(SALESFORCE_ID)
    ]
    recommendation_provenance = payload["component_provenance"][
        "recommendation"
    ]
    assert recommendation_provenance["analyzer"] == "recommendation"
    assert recommendation_provenance["judge"] == "semantic-judge"
    assert recommendation_provenance["provider"] == "gemini"
    assert recommendation_provenance["prompt_version"] == (
        "recommendation-prompt-1.0.0"
    )
    assert repository.find_many_calls == 2
    assert repository.capture_batch_calls == 1
    assert repository.normalization_batch_calls == 1


@pytest.mark.parametrize(
    "status",
    [NormalizationStatus.NO_RESPONSE, NormalizationStatus.PARSE_ERROR],
)
def test_run_detail_preserves_unavailable_response_status(
    status: NormalizationStatus,
) -> None:
    fixture = run_fixture(80_010 + len(status.value), status=status)
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs/{fixture.capture.id}"
        )

    assert response.status_code == 200
    assert response.json()["normalization_status"] == status.value
    assert response.json()["text_available"] is False
    assert response.json()["normalization"]["response"] is None


def test_run_outside_snapshot_is_not_visible() -> None:
    fixture = run_fixture()
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs/{uuid_from_int(999)}"
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "snapshot_run_not_found"


def test_missing_exact_normalization_is_integrity_error() -> None:
    fixture = run_fixture()
    repository, snapshot = repository_for_runs([fixture])
    repository.normalizations.clear()

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs/{fixture.capture.id}"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"


def test_invalid_evidence_span_is_not_silently_adjusted() -> None:
    fixture = run_fixture()
    repository, snapshot = repository_for_runs([fixture])
    normalized = NormalizedProbe.model_validate(fixture.normalization.document)
    assert normalized.response is not None
    corrupted_document = normalized.model_copy(
        update={
            "response": NormalizedResponse(
                text="X" + normalized.response.text[1:]
            )
        }
    )
    repository.normalizations[fixture.normalization.id] = replace(
        fixture.normalization,
        document=corrupted_document.model_dump(mode="json"),
        document_sha256=canonical_document_sha256(corrupted_document),
    )

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs/{fixture.capture.id}"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"


def test_missing_atomic_source_is_integrity_error() -> None:
    fixture = run_fixture()
    repository, snapshot = repository_for_runs([fixture])
    repository.analyses.pop(fixture.atomic[0].id)

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/runs/{fixture.capture.id}"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"

