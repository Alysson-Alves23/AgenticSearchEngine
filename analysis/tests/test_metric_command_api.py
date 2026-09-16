from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_metrics import HUBSPOT_ID, MemoryAnalysisStore, _document, _input

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.metrics.commands import MetricSnapshotCommands
from agent_visibility_analysis.metrics.model import (
    MetricScope,
    canonical_document_sha256,
)
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.metrics.service import MetricsService


class SnapshotStore:
    def __init__(self):
        self.rows = {}
        self.saves = 0

    def find_by_scope(self, identity):
        return next((row for row in self.rows.values() if row.scope_sha256 == identity), None)

    def save(self, snapshot):
        self.saves += 1
        identity = uuid4()
        self.rows[identity] = PersistedMetricSnapshot(
            id=identity, metric_set=snapshot.metric_set,
            schema_version=snapshot.schema_version, calculator=snapshot.calculator,
            calculator_version=snapshot.calculator_version, scope_sha256=snapshot.scope_sha256,
            document=snapshot.model_dump(mode="json"),
            document_sha256=canonical_document_sha256(snapshot), created_at=datetime.now(UTC))
        return identity

    def find(self, identity):
        return self.rows.get(identity)


def commands():
    sources = [_input(8001, _document(1, [HUBSPOT_ID])),
               _input(8002, _document(2, [HUBSPOT_ID]))]
    store = SnapshotStore()
    service = MetricSnapshotCommands(MetricsService(MemoryAnalysisStore(sources)), store)
    return service, store, [item.reference.analysis_id for item in sources]


def test_reordered_scope_reuses_snapshot_without_recalculation(monkeypatch):
    service, store, ids = commands()
    first = service.create(MetricScope(consolidated_analysis_ids=ids))
    monkeypatch.setattr("agent_visibility_analysis.metrics.commands.MetricsCalculator.calculate",
                        Mock(side_effect=AssertionError("must reuse stored calculation")))
    second = service.create(MetricScope(consolidated_analysis_ids=list(reversed(ids))))
    assert first.id == second.id
    assert store.saves == 1
    assert first.document["coverage"]["selected_probe_count"] == 2


def test_command_auth_validation_missing_source_and_exact_response():
    service, _, ids = commands()
    app = create_app(settings=ApiSettings(ANALYSIS_DATABASE_URL=None,
                                         ANALYSIS_INTERNAL_TOKEN="test-token"),
                     metric_snapshot_commands=service)
    path = "/internal/v1/analysis/metric-snapshots"
    headers = {"Authorization": "Bearer test-token", "X-Request-ID": "metric-command"}
    with TestClient(app) as client:
        assert client.post(path, json={"consolidated_analysis_ids": list(map(str, ids))}).status_code == 401
        for invalid in [[], [str(ids[0]), str(ids[0])], ["invalid-uuid"]]:
            assert client.post(path, json={"consolidated_analysis_ids": invalid}, headers=headers).status_code == 422
        assert client.post(path, json={"consolidated_analysis_ids": [str(uuid4())]}, headers=headers).status_code == 404
        response = client.post(path, json={"consolidated_analysis_ids": list(map(str, ids))}, headers=headers)
        repeated = client.post(path, json={"consolidated_analysis_ids": list(map(str, reversed(ids)))}, headers=headers)
    assert response.status_code == 201
    assert response.json() == repeated.json()
    assert response.headers["X-Request-ID"] == "metric-command"
    assert response.json()["consolidated_analysis_ids"] == sorted(map(str, ids))
    assert UUID(response.json()["metric_snapshot_id"])


def test_changed_calculator_version_does_not_reuse_old_snapshot(monkeypatch):
    service, store, ids = commands()
    first = service.create(MetricScope(consolidated_analysis_ids=ids))
    monkeypatch.setattr("agent_visibility_analysis.metrics.commands.MetricsCalculator.VERSION", "test-new")
    second = service.create(MetricScope(consolidated_analysis_ids=ids))
    assert first.id != second.id
    assert store.saves == 2


def test_changed_scope_does_not_reuse_old_snapshot():
    service, store, ids = commands()
    first = service.create(MetricScope(consolidated_analysis_ids=ids))
    second = service.create(MetricScope(consolidated_analysis_ids=ids[:1]))
    assert first.id != second.id
    assert store.saves == 2


def test_corrupt_cached_snapshot_is_rejected():
    service, _, ids = commands()
    cached = service.create(MetricScope(consolidated_analysis_ids=ids))
    cached.document["scope_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        service.create(MetricScope(consolidated_analysis_ids=ids))
