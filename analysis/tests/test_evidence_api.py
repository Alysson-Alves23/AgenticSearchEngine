from __future__ import annotations

from dataclasses import replace

from api_test_data import persisted_consolidated, uuid_from_int
from fastapi.testclient import TestClient
from run_api_test_data import (
    HUBSPOT_ID,
    SALESFORCE_ID,
    RunFixture,
    run_fixture,
)
from test_api_foundation import AUTH_HEADERS, FakeDatabase, settings
from test_run_api import client_for_runs, repository_for_runs

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.evidence_query_service import (
    EvidenceQueryService,
)
from agent_visibility_analysis.api.run_query_service import RunQueryService
from agent_visibility_analysis.api.snapshot_query_service import (
    SnapshotQueryService,
)
from agent_visibility_analysis.metrics.model import canonical_document_sha256
from agent_visibility_analysis.normalization.model import (
    NormalizedProbe,
    NormalizedResponse,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    CitationAttributionAnalysis,
    CitationSourceObservation,
    CitationSupportAttribution,
    CitationSupportLocalizationStatus,
    ConsolidatedProbeAnalysis,
)


def test_evidence_library_projects_all_semantic_types_with_provenance() -> None:
    fixture = run_fixture(101_001)
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence?limit=100"
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["snapshot_id"] == str(snapshot.id)
    assert {item["evidence_type"] for item in payload["items"]} == {
        "recommendation",
        "perception",
        "ranking",
        "ranking_relation",
        "citation",
    }
    for item in payload["items"]:
        if item["text"] is not None:
            assert fixture.normalization.document["response"]["text"][
                item["start"] : item["end"]
            ] == item["text"]
        assert item["provider"] == "gemini"
        assert item["requested_model"] == "gemini-test-model"
        assert item["source_provenance"]["analysis_id"]
        assert item["consolidated_analysis"]["analysis_id"] == str(
            fixture.consolidated.id
        )
    recommendation = next(
        item
        for item in payload["items"]
        if item["evidence_type"] == "recommendation"
    )
    assert recommendation["recommendation_decision"] == "RECOMMENDED"
    assert recommendation["recommendation_strength"] == "PRIMARY"
    perception = next(
        item
        for item in payload["items"]
        if item["evidence_type"] == "perception"
    )
    assert perception["text"] == "popular"
    assert perception["polarity"] == "NEUTRAL"


def test_evidence_filters_entity_type_polarity_provider_model_and_run() -> None:
    first = run_fixture(102_001)
    second = run_fixture(102_002)
    repository, snapshot = repository_for_runs([first, second])
    endpoint = f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence"

    with client_for_runs(repository) as client:
        perception = client.get(
            endpoint,
            params={
                "entity_id": str(HUBSPOT_ID),
                "evidence_type": "perception",
                "polarity": "NEUTRAL",
                "provider": "gemini",
                "model": "gemini-test-model",
                "run_id": str(first.capture.id),
            },
        )
        recommendation = client.get(
            endpoint,
            params={
                "entity_id": str(SALESFORCE_ID),
                "evidence_type": "recommendation",
            },
        )
        excluded = client.get(
            endpoint,
            params={"provider": "openai"},
        )

    assert perception.status_code == 200
    assert [item["text"] for item in perception.json()["items"]] == [
        "popular"
    ]
    assert len(recommendation.json()["items"]) == 2
    assert all(
        item["entity_id"] == str(SALESFORCE_ID)
        for item in recommendation.json()["items"]
    )
    assert excluded.json()["items"] == []


def test_evidence_cursor_is_deterministic_and_bound_to_its_filters() -> None:
    first = run_fixture(103_001)
    second = run_fixture(103_002)
    repository, snapshot = repository_for_runs([first, second])
    endpoint = f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence"

    collected: list[tuple[str, str | None, str | None]] = []
    cursor = None
    with client_for_runs(repository) as client:
        while True:
            response = client.get(
                endpoint,
                params={"limit": 3, **({"cursor": cursor} if cursor else {})},
            )
            assert response.status_code == 200
            collected.extend(
                (
                    item["run_id"],
                    item["evidence_type"],
                    item["text"],
                )
                for item in response.json()["items"]
            )
            cursor = response.json()["next_cursor"]
            if cursor is None:
                break

        first_page = client.get(endpoint, params={"limit": 2}).json()
        mismatched = client.get(
            endpoint,
            params={
                "limit": 2,
                "cursor": first_page["next_cursor"],
                "evidence_type": "perception",
            },
        )

    assert len(collected) == 10
    assert len(set(collected)) == 10
    assert collected[0][0] == str(second.capture.id)
    assert mismatched.status_code == 400
    assert mismatched.json()["error"]["code"] == "invalid_cursor"


def test_evidence_rejects_invalid_cursor() -> None:
    fixture = run_fixture(104_001)
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence",
            params={"cursor": "not-a-cursor"},
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


def _with_unattributed_multi_source_citation(
    fixture: RunFixture,
) -> RunFixture:
    original_persisted = fixture.atomic[4]
    original = CitationAttributionAnalysis.model_validate(
        original_persisted.document
    )
    sources = [
        *original.citations,
        CitationSourceObservation(
            source_index=1,
            url="https://example.test/second-source",
            title="Second source",
        ),
    ]
    supports = [
        *original.supports,
        CitationSupportAttribution(
            support_index=1,
            source_indices=[0, 1],
            localization_status=CitationSupportLocalizationStatus.UNLOCATABLE,
            entity_ids=[],
        ),
    ]
    citation_document = original.model_copy(
        update={"citations": sources, "supports": supports}
    )
    citation_persisted = replace(
        original_persisted,
        id=uuid_from_int(1_140_055),
        execution_key="unattributed-citation",
        document=citation_document.model_dump(mode="json"),
        document_sha256=canonical_document_sha256(citation_document),
    )
    citation_reference = AnalysisComponentReference(
        analysis_id=citation_persisted.id,
        analysis_type="citation_attribution",
        document_sha256=citation_persisted.document_sha256,
    )
    consolidated = ConsolidatedProbeAnalysis.model_validate(
        fixture.consolidated.document
    )
    consolidated_document = consolidated.model_copy(
        update={
            "sources": consolidated.sources.model_copy(
                update={"citation_attribution": citation_reference}
            ),
            "citations": sources,
            "citation_supports": supports,
        }
    )
    consolidated_persisted = persisted_consolidated(
        1_040_059,
        consolidated_document,
    )
    return replace(
        fixture,
        consolidated=consolidated_persisted,
        atomic=(*fixture.atomic[:4], citation_persisted),
    )


def test_citation_evidence_preserves_multiple_sources_and_unattributed_support() -> None:
    fixture = _with_unattributed_multi_source_citation(run_fixture(104_005))
    repository, snapshot = repository_for_runs([fixture])

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence",
            params={"evidence_type": "citation", "limit": 100},
        )

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    unattributed = next(item for item in items if item["entity_id"] is None)
    assert unattributed["entity_ids"] == []
    assert unattributed["localization_status"] == "UNLOCATABLE"
    assert unattributed["start"] is None
    assert unattributed["end"] is None
    assert unattributed["text"] is None
    assert unattributed["source_indices"] == [0, 1]
    assert [source["source_index"] for source in unattributed["sources"]] == [
        0,
        1,
    ]


def test_evidence_projection_enforces_explicit_scope_bound() -> None:
    fixture = run_fixture(105_001)
    repository, snapshot = repository_for_runs([fixture])
    snapshot_query_service = SnapshotQueryService(repository)
    run_query_service = RunQueryService(snapshot_query_service, repository)
    evidence_query_service = EvidenceQueryService(snapshot_query_service, run_query_service)
    evidence_query_service.MAX_SCOPE_RUNS = 0
    app = create_app(
        settings=settings(),
        database=FakeDatabase(),
        snapshot_query_service=snapshot_query_service,
        run_query_service=run_query_service,
        evidence_query_service=evidence_query_service,
    )

    with TestClient(
        app,
        raise_server_exceptions=False,
        headers=AUTH_HEADERS,
    ) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence"
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "evidence_scope_too_large"


def test_evidence_library_rejects_non_literal_unicode_span() -> None:
    fixture = run_fixture(105_002)
    repository, snapshot = repository_for_runs([fixture])
    normalized = NormalizedProbe.model_validate(fixture.normalization.document)
    assert normalized.response is not None
    corrupted = normalized.model_copy(
        update={
            "response": NormalizedResponse(
                text="X" + normalized.response.text[1:]
            )
        }
    )
    repository.normalizations[fixture.normalization.id] = replace(
        fixture.normalization,
        document=corrupted.model_dump(mode="json"),
        document_sha256=canonical_document_sha256(corrupted),
    )

    with client_for_runs(repository) as client:
        response = client.get(
            f"/internal/v1/analysis/metric-snapshots/{snapshot.id}/evidence"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "read_model_integrity_error"



