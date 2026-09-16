from __future__ import annotations

from api_test_data import MemoryAnalysisReadRepository
from run_api_test_data import SALESFORCE_ID, run_fixture

from agent_visibility_analysis.api.entity_service import EntityQueryService
from agent_visibility_analysis.api.evidence_query_service import (
    EvidenceFilters,
    EvidenceQueryService,
)
from agent_visibility_analysis.api.run_query_service import RunQueryService
from agent_visibility_analysis.api.snapshot_query_service import SnapshotQueryService


def _services(fixture):
    repository = MemoryAnalysisReadRepository(
        [fixture.snapshot],
        [fixture.consolidated, *fixture.atomic],
        [fixture.normalization],
        [fixture.capture],
    )
    snapshots = SnapshotQueryService(repository)
    runs = RunQueryService(snapshots, repository)
    return repository, snapshots, runs, EntityQueryService(snapshots, runs), EvidenceQueryService(snapshots, runs)


def test_query_services_are_usable_without_fastapi() -> None:
    fixture = run_fixture(130_001)
    repository, snapshots, runs, entities, evidence = _services(fixture)

    scope = snapshots.get_scope(fixture.snapshot_id)
    run_page = runs.list_runs(
        fixture.snapshot_id,
        limit=10,
        cursor=None,
        provider=None,
        model=None,
        normalization_status=None,
        entity_id=None,
        recommendation_decision=None,
    )
    run_detail = runs.get_run(fixture.snapshot_id, fixture.capture.id)
    entity_list = entities.list_entities(fixture.snapshot_id)
    entity_detail = entities.get_entity(fixture.snapshot_id, SALESFORCE_ID)
    evidence_page = evidence.list_evidence(
        fixture.snapshot_id,
        limit=100,
        cursor=None,
        filters=EvidenceFilters(),
    )

    assert len(scope.consolidated) == 1
    assert run_page.items[0].run_id == fixture.capture.id
    assert run_detail.context.capture.query == "Qual CRM devo escolher?"
    assert {item.canonical_name for item in entity_list.items} == {
        "HubSpot",
        "Salesforce",
    }
    assert entity_detail.entity.canonical_name == "Salesforce"
    assert evidence_page.items
    assert repository.find_many_calls == 9
    assert repository.normalization_batch_calls == 4
    assert repository.capture_batch_calls == 4
