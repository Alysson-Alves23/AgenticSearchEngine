from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from typing import Any, Self

import pytest

from agent_visibility_analysis import deployment
from agent_visibility_analysis.api import __main__ as api_main
from agent_visibility_analysis.api import healthcheck


def test_deployment_rejects_unsafe_runtime_role_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "ANALYSIS_MIGRATION_DATABASE_URL",
        "postgresql://owner:test@localhost/db",
    )
    monkeypatch.setenv("ANALYSIS_RUNTIME_PASSWORD", "runtime-secret")
    monkeypatch.setenv("ANALYSIS_RUNTIME_USER", "unsafe;DROP ROLE owner")

    with pytest.raises(
        deployment.DeploymentConfigurationError,
        match="simple PostgreSQL identifier",
    ):
        deployment.migrate_and_apply_permissions()


def test_deployment_root_can_be_explicitly_configured(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    (tmp_path / "sql").mkdir()
    (tmp_path / "alembic.ini").write_text("[alembic]", encoding="utf-8")
    (tmp_path / "sql" / "permissions.sql").write_text("", encoding="utf-8")
    monkeypatch.setenv("ANALYSIS_DEPLOYMENT_ROOT", str(tmp_path))

    assert deployment._deployment_root() == tmp_path


class _CaptureSchemaConnection:
    def execute(self, statement: str) -> _CaptureSchemaConnection:
        assert "to_regclass" in statement
        return self

    def fetchone(self) -> tuple[str, str, str]:
        return ("probe_runs", "probe_artifacts", "probe_jobs")


def test_capture_schema_wait_accepts_an_immediately_ready_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS", "0")

    deployment._wait_for_capture_schema(_CaptureSchemaConnection())  # type: ignore[arg-type]


def test_capture_schema_wait_rejects_unbounded_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS", "301")

    with pytest.raises(
        deployment.DeploymentConfigurationError,
        match="between 0 and 300",
    ):
        deployment._wait_for_capture_schema(  # type: ignore[arg-type]
            _CaptureSchemaConnection()
        )


def test_api_module_uses_environment_bind_and_bounded_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: dict[str, Any] = {}
    monkeypatch.setenv("ALLEAD_ENGINE_API_HOST", "127.0.0.2")
    monkeypatch.setenv("ALLEAD_ENGINE_API_PORT", "18090")
    monkeypatch.setattr(
        api_main.uvicorn,
        "run",
        lambda app, **kwargs: received.update({"app": app, **kwargs}),
    )

    api_main.main()

    assert received == {
        "app": "agent_visibility_analysis.api.app:app",
        "host": "127.0.0.2",
        "port": 18090,
        "timeout_keep_alive": 10,
        "timeout_graceful_shutdown": 10,
        "access_log": False,
    }


class _HealthResponse(BytesIO):
    status = 200

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_container_healthcheck_requires_ready_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _HealthResponse(json.dumps({"status": "ok"}).encode())
    monkeypatch.setattr(healthcheck, "urlopen", lambda *args, **kwargs: response)
    monkeypatch.setenv("ALLEAD_ENGINE_API_PORT", "8090")

    healthcheck.main()
