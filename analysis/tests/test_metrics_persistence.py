from __future__ import annotations

import os
from hashlib import sha256
from uuid import UUID

import orjson
import psycopg
import pytest

from agent_visibility_analysis.metrics.model import (
    MetricCoverage,
    MetricExclusions,
    MetricSnapshot,
    scope_sha256,
)
from agent_visibility_analysis.metrics.repository import (
    MetricSnapshotRepository,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
)


def database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def connect_factory():
    dsn = database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    return connect


def snapshot(scope_suffix: str = "1") -> MetricSnapshot:
    references = [
        AnalysisComponentReference(
            analysis_id=UUID("11111111-1111-1111-1111-111111111111"),
            analysis_type="consolidated_probe",
            document_sha256=scope_suffix * 64,
        )
    ]
    return MetricSnapshot(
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
            selected_probe_count=1,
            eligible_probe_count=1,
            excluded_probe_count=0,
            exclusions=MetricExclusions(),
        ),
        entities=[],
    )


def test_metric_snapshot_round_trip_is_idempotent() -> None:
    repository = MetricSnapshotRepository(connect_factory())
    document = snapshot()

    first_id = repository.save(document)
    second_id = repository.save(document)
    persisted = repository.find(first_id)

    assert first_id == second_id
    assert persisted is not None
    assert persisted.metric_set == "visibility"
    assert persisted.scope_sha256 == document.scope_sha256
    assert persisted.document == document.model_dump(mode="json")
    assert persisted.document_sha256 == sha256(
        orjson.dumps(
            document.model_dump(mode="json"),
            option=orjson.OPT_SORT_KEYS,
        )
    ).hexdigest()


def test_different_metric_scope_creates_a_new_snapshot() -> None:
    repository = MetricSnapshotRepository(connect_factory())
    first_id = repository.save(snapshot("1"))
    second_id = repository.save(snapshot("3"))

    assert first_id != second_id
