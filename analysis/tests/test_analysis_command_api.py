from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.jobs.model import (
    AnalysisBatch,
    AnalysisBatchItem,
    AnalysisJobState,
)
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
)

BATCH_ID = UUID("20000000-0000-0000-0000-000000000071")
RETRY_BATCH_ID = UUID("20000000-0000-0000-0000-000000000072")
ITEM_ID = UUID("30000000-0000-0000-0000-000000000071")
RUN_ID = UUID("10000000-0000-0000-0000-000000000071")
CONTEXT_ID = UUID("40000000-0000-0000-0000-000000000071")
NOW = datetime(2026, 9, 11, tzinfo=UTC)
TOKEN = "analysis-test-token"


class _Database:
    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def check(self) -> None:
        return None


def _batch(
    *,
    batch_id: UUID = BATCH_ID,
    external_execution_id: str = "execution-71",
    state: AnalysisJobState = AnalysisJobState.PENDING,
) -> AnalysisBatch:
    return AnalysisBatch(
        id=batch_id,
        idempotency_key=external_execution_id,
        request_sha256="a" * 64,
        context_reference=AnalysisContextReference(
            context_id=CONTEXT_ID,
            context_sha256="b" * 64,
        ),
        analysis_profile=AnalysisPipelineProfile(),
        resolved_profile_sha256="c" * 64,
        state=state,
        total_items=1,
        succeeded_items=0,
        failed_items=1 if state is AnalysisJobState.FAILED else 0,
        created_at=NOW,
        finished_at=NOW if state is AnalysisJobState.FAILED else None,
    )


def _item() -> AnalysisBatchItem:
    return AnalysisBatchItem(
        id=ITEM_ID,
        batch_id=BATCH_ID,
        run_id=RUN_ID,
        state=AnalysisJobState.PENDING,
        attempt_count=0,
        max_attempts=3,
        available_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


class _Commands:
    def __init__(self) -> None:
        self.batch = _batch()
        self.items = (_item(),)
        self.created: dict[str, Any] | None = None
        self.retried: dict[str, Any] | None = None

    def create_batch(self, **kwargs: Any) -> AnalysisBatch:
        self.created = kwargs
        return self.batch

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None:
        return self.batch if batch_id == self.batch.id else None

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]:
        assert batch_id == self.batch.id
        return self.items

    def retry_batch(self, **kwargs: Any) -> AnalysisBatch:
        self.retried = kwargs
        return _batch(
            batch_id=RETRY_BATCH_ID,
            external_execution_id=kwargs["idempotency_key"],
        )


def _settings(*, token: str | None = TOKEN) -> ApiSettings:
    return ApiSettings(
        ANALYSIS_DATABASE_URL=None,
        ANALYSIS_INTERNAL_TOKEN=token,
    )


def _request() -> dict[str, object]:
    return {
        "external_execution_id": "execution-71",
        "analysis_context_id": str(CONTEXT_ID),
        "analysis_context_sha256": "b" * 64,
        "run_ids": [str(RUN_ID)],
        "analysis_profile": AnalysisPipelineProfile().model_dump(mode="json"),
        "max_attempts": 4,
    }


def _client(commands: _Commands, *, token: str | None = TOKEN) -> TestClient:
    return TestClient(
        create_app(
            settings=_settings(token=token),
            database=_Database(),  # type: ignore[arg-type]
            analysis_batch_commands=commands,
        )
    )


def test_command_routes_require_constant_contract_bearer_auth() -> None:
    commands = _Commands()
    with _client(commands) as client:
        missing = client.post(
            "/internal/v1/analysis/batches",
            json=_request(),
        )
        wrong = client.post(
            "/internal/v1/analysis/batches",
            json=_request(),
            headers={"Authorization": "Bearer wrong-secret"},
        )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert wrong.headers["WWW-Authenticate"] == "Bearer"
    assert wrong.json()["error"]["code"] == "invalid_internal_token"
    assert "wrong-secret" not in wrong.text
    assert commands.created is None


def test_unconfigured_internal_auth_fails_closed() -> None:
    with _client(_Commands(), token=None) as client:
        response = client.post(
            "/internal/v1/analysis/batches",
            json=_request(),
            headers={"Authorization": "Bearer any-value"},
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "internal_auth_unconfigured"


def test_create_get_and_retry_batch_commands() -> None:
    commands = _Commands()
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with _client(commands) as client:
        created = client.post(
            "/internal/v1/analysis/batches",
            json=_request(),
            headers=headers,
        )
        detail = client.get(
            f"/internal/v1/analysis/batches/{BATCH_ID}",
            headers=headers,
        )
        retried = client.post(
            f"/internal/v1/analysis/batches/{BATCH_ID}/retry",
            json={"external_execution_id": "execution-71-retry-1"},
            headers=headers,
        )

    assert created.status_code == 202
    assert created.json()["analysis_batch_id"] == str(BATCH_ID)
    assert created.json()["status"] == "PENDING"
    assert commands.created is not None
    assert commands.created["idempotency_key"] == "execution-71"
    assert commands.created["run_ids"] == [RUN_ID]
    assert commands.created["max_attempts"] == 4
    assert detail.status_code == 200
    assert detail.json()["analysis_context_id"] == str(CONTEXT_ID)
    assert detail.json()["resolved_profile_sha256"] == "c" * 64
    assert detail.json()["items"][0]["run_id"] == str(RUN_ID)
    assert retried.status_code == 202
    assert retried.json()["analysis_batch_id"] == str(RETRY_BATCH_ID)
    assert commands.retried == {
        "batch_id": BATCH_ID,
        "idempotency_key": "execution-71-retry-1",
    }


def test_missing_batch_uses_sanitized_not_found_error() -> None:
    with _client(_Commands()) as client:
        response = client.get(
            "/internal/v1/analysis/batches/ffffffff-ffff-ffff-ffff-ffffffffffff",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "analysis_batch_not_found"


def test_command_validation_rejects_duplicate_runs_without_calling_service() -> None:
    commands = _Commands()
    request = _request()
    request["run_ids"] = [str(RUN_ID), str(RUN_ID)]
    with _client(commands) as client:
        response = client.post(
            "/internal/v1/analysis/batches",
            json=request,
            headers={"Authorization": f"Bearer {TOKEN}"},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "request_validation_error"
    assert commands.created is None
