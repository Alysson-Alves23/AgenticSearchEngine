from __future__ import annotations

from dataclasses import replace

import pytest
from api_test_data import (
    MemoryAnalysisReadRepository,
    consolidated_document,
    persisted_consolidated,
    persisted_snapshot,
    three_snapshot_repository,
    uuid_from_int,
)
from fastapi.testclient import TestClient
from test_api_foundation import AUTH_HEADERS, FakeDatabase, settings

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.snapshot_query_service import (
    ReadModelIntegrityError,
    SnapshotQueryService,
)
from agent_visibility_analysis.metrics.model import (
    MetricCoverage,
    MetricExclusions,
    MetricSnapshot,
    canonical_document_sha256,
    scope_sha256,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    ConsolidatedProbeAnalysis,
)


def client_for(repository: MemoryAnalysisReadRepository) -> TestClient:
    return TestClient(
        create_app(
            settings=settings(),
            database=FakeDatabase(),
            snapshot_query_service=SnapshotQueryService(repository),
        ),
        raise_server_exceptions=False,
        headers=AUTH_HEADERS,
    )


def test_snapshot_detail_validates_scope_and_uses_one_batch_read() -> None:
    first = persisted_consolidated(101, consolidated_document(1))
    second = persisted_consolidated(102, consolidated_document(2))
    snapshot = persisted_snapshot(201, [first, second])
    repository = MemoryAnalysisReadRepository([snapshot], [first, second])

    with client_for(repository) as client:
        response = client.get(f"/internal/v1/analysis/metric-snapshots/{snapshot.id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == str(snapshot.id)
    assert payload["scope_sha256"] == snapshot.scope_sha256
    assert payload["document_sha256"] == snapshot.document_sha256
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
    assert repository.find_many_calls == 1
    assert repository.find_many_requested == [first.id, second.id]


def test_snapshot_not_found_has_specific_error_contract() -> None:
    repository = MemoryAnalysisReadRepository([], [])
    with client_for(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{uuid_from_int(999)}",
            headers={"X-Request-ID": "snapshot-missing"},
        )

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "metric_snapshot_not_found",
            "message": "Metric snapshot was not found",
            "request_id": "snapshot-missing",
        }
    }


def test_snapshot_document_hash_mismatch_is_integrity_error() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    corrupted = replace(snapshot, document_sha256="f" * 64)
    repository = MemoryAnalysisReadRepository([corrupted], [analysis])

    with client_for(repository) as client:
        response = client.get(f"/internal/v1/analysis/metric-snapshots/{snapshot.id}")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"


def test_snapshot_scope_hash_mismatch_is_integrity_error() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    payload = dict(snapshot.document)
    payload["scope_sha256"] = "f" * 64
    corrupted = replace(snapshot, document=payload, document_sha256="e" * 64)
    repository = MemoryAnalysisReadRepository([corrupted], [analysis])

    with client_for(repository) as client:
        response = client.get(f"/internal/v1/analysis/metric-snapshots/{snapshot.id}")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"


def test_missing_consolidated_is_integrity_error() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    repository = MemoryAnalysisReadRepository([snapshot], [])

    with pytest.raises(ReadModelIntegrityError, match="missing=1"):
        SnapshotQueryService(repository).get_scope(snapshot.id)


@pytest.mark.parametrize("corruption", ["hash", "type"])
def test_consolidated_reference_mismatch_is_integrity_error(
    corruption: str,
) -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    if corruption == "hash":
        analysis = replace(analysis, document_sha256="f" * 64)
    else:
        analysis = replace(analysis, analysis_type="recommendation")
    repository = MemoryAnalysisReadRepository([snapshot], [analysis])

    with pytest.raises(ReadModelIntegrityError):
        SnapshotQueryService(repository).get_scope(snapshot.id)


def test_duplicate_run_across_consolidated_documents_is_rejected() -> None:
    first = persisted_consolidated(101, consolidated_document(1))
    second_document = consolidated_document(1, normalization_number=10_002)
    second = persisted_consolidated(102, second_document)
    references = [
        AnalysisComponentReference(
            analysis_id=item.id,
            analysis_type="consolidated_probe",
            document_sha256=item.document_sha256,
        )
        for item in (first, second)
    ]
    document = MetricSnapshot(
        metric_set="visibility",
        schema_version="1.0",
        calculator="visibility-metrics",
        calculator_version="1.0.0",
        scope_sha256=scope_sha256(
            references,
            calculator="visibility-metrics",
            calculator_version="1.0.0",
            schema_version="1.0",
        ),
        consolidated_analyses=references,
        coverage=MetricCoverage(
            selected_probe_count=2,
            eligible_probe_count=2,
            excluded_probe_count=0,
            exclusions=MetricExclusions(),
        ),
        entities=[],
    )
    snapshot = replace(
        persisted_snapshot(201, [first]),
        scope_sha256=document.scope_sha256,
        document=document.model_dump(mode="json"),
        document_sha256=canonical_document_sha256(document),
    )
    repository = MemoryAnalysisReadRepository([snapshot], [first, second])

    with pytest.raises(ReadModelIntegrityError, match="one run"):
        SnapshotQueryService(repository).get_scope(snapshot.id)


def test_consolidated_document_hash_is_recomputed() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    document = dict(analysis.document)
    document["language"] = "en-US"
    corrupted = replace(analysis, document=document)
    repository = MemoryAnalysisReadRepository([snapshot], [corrupted])

    with pytest.raises(ReadModelIntegrityError, match="document hash"):
        SnapshotQueryService(repository).get_scope(snapshot.id)


def test_snapshot_history_uses_deterministic_keyset_pagination() -> None:
    repository = three_snapshot_repository()

    with client_for(repository) as client:
        first_page = client.get("/internal/v1/analysis/metric-snapshots?limit=2")
        cursor = first_page.json()["next_cursor"]
        second_page = client.get(
            "/internal/v1/analysis/metric-snapshots",
            params={"limit": 2, "cursor": cursor},
        )

    assert first_page.status_code == 200
    assert [item["id"] for item in first_page.json()["items"]] == [
        str(uuid_from_int(203)),
        str(uuid_from_int(202)),
    ]
    assert cursor is not None
    assert [item["id"] for item in second_page.json()["items"]] == [
        str(uuid_from_int(201))
    ]
    assert second_page.json()["next_cursor"] is None


def test_invalid_cursor_and_limit_are_rejected() -> None:
    repository = three_snapshot_repository()
    with client_for(repository) as client:
        cursor_response = client.get(
            "/internal/v1/analysis/metric-snapshots?cursor=not-valid-base64"
        )
        limit_response = client.get("/internal/v1/analysis/metric-snapshots?limit=101")

    assert cursor_response.status_code == 400
    assert cursor_response.json()["error"]["code"] == "invalid_cursor"
    assert limit_response.status_code == 422


def test_snapshot_rejects_duplicate_consolidated_ids() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    payload = dict(snapshot.document)
    references = list(payload["consolidated_analyses"])
    payload["consolidated_analyses"] = [references[0], references[0]]
    corrupted = replace(snapshot, document=payload)
    repository = MemoryAnalysisReadRepository([corrupted], [analysis])

    with pytest.raises(ReadModelIntegrityError, match="document is invalid"):
        SnapshotQueryService(repository).get_scope(snapshot.id)


def test_consolidated_row_metadata_must_match_document() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    mismatched = replace(analysis, run_id=uuid_from_int(999))
    repository = MemoryAnalysisReadRepository([snapshot], [mismatched])

    with pytest.raises(ReadModelIntegrityError, match="run metadata"):
        SnapshotQueryService(repository).get_scope(snapshot.id)


def test_reference_sha_is_literal_persisted_document_hash() -> None:
    analysis = persisted_consolidated(101, consolidated_document(1))
    snapshot = persisted_snapshot(201, [analysis])
    parsed = ConsolidatedProbeAnalysis.model_validate(analysis.document)
    reference = AnalysisComponentReference.model_validate(
        snapshot.document["consolidated_analyses"][0]
    )

    assert reference.document_sha256 == canonical_document_sha256(parsed)



