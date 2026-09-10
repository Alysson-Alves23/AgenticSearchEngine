from __future__ import annotations

import os
import re

import pytest
from fastapi.testclient import TestClient

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings


class FakeDatabase:
    def __init__(self, *, failure: Exception | None = None) -> None:
        self.failure = failure
        self.opened = False
        self.closed = False
        self.check_calls = 0

    def open(self) -> None:
        self.opened = True

    def close(self) -> None:
        self.closed = True

    def check(self) -> None:
        self.check_calls += 1
        if self.failure is not None:
            raise self.failure


def settings() -> ApiSettings:
    return ApiSettings(
        ANALYSIS_DATABASE_URL=None,
        ALLEAD_ENGINE_CORS_ORIGINS="http://localhost:3000",
    )


def test_liveness_does_not_check_database_and_pool_has_lifecycle() -> None:
    database = FakeDatabase(failure=RuntimeError("database is down"))
    application = create_app(settings=settings(), database=database)

    with TestClient(application) as client:
        response = client.get("/internal/v1/analysis/health/live")
        assert database.opened is True
        assert database.closed is False

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert database.check_calls == 0
    assert database.closed is True
    assert application.title == "Allead Engine API"
    assert application.version == "v1"


def test_readiness_returns_ok_when_database_is_reachable() -> None:
    database = FakeDatabase()
    with TestClient(
        create_app(settings=settings(), database=database)
    ) as client:
        response = client.get("/internal/v1/analysis/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert database.check_calls == 1


def test_readiness_returns_sanitized_error_when_database_fails() -> None:
    database = FakeDatabase(
        failure=RuntimeError(
            "postgresql://secret-user:secret-password@database/internal"
        )
    )
    with TestClient(
        create_app(settings=settings(), database=database),
        raise_server_exceptions=False,
    ) as client:
        response = client.get(
            "/internal/v1/analysis/health/ready",
            headers={"X-Request-ID": "ready-check-1"},
        )

    assert response.status_code == 503
    assert response.headers["X-Request-ID"] == "ready-check-1"
    assert response.json() == {
        "error": {
            "code": "database_unavailable",
            "message": "The analysis database is unavailable",
            "request_id": "ready-check-1",
        }
    }
    assert "secret-password" not in response.text


def test_missing_route_uses_error_envelope_and_generated_request_id() -> None:
    with TestClient(
        create_app(settings=settings(), database=FakeDatabase())
    ) as client:
        response = client.get("/missing")

    request_id = response.headers["X-Request-ID"]
    assert response.status_code == 404
    assert re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",
        request_id,
    )
    assert response.json()["error"] == {
        "code": "route_not_found",
        "message": "The requested route was not found",
        "request_id": request_id,
    }


def test_validation_and_unexpected_errors_use_sanitized_envelope() -> None:
    application = create_app(settings=settings(), database=FakeDatabase())

    @application.get("/_test/validated")
    def validated(count: int) -> dict[str, int]:
        return {"count": count}

    @application.get("/_test/failure")
    def failure() -> None:
        raise RuntimeError("secret-password-must-not-leak")

    with TestClient(application, raise_server_exceptions=False) as client:
        invalid = client.get("/_test/validated?count=not-a-number")
        failed = client.get("/_test/failure")

    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "request_validation_error"
    assert failed.status_code == 500
    assert failed.json()["error"]["code"] == "internal_error"
    assert "secret-password" not in failed.text


def test_invalid_request_id_is_replaced() -> None:
    with TestClient(
        create_app(settings=settings(), database=FakeDatabase())
    ) as client:
        response = client.get(
            "/internal/v1/analysis/health/live",
            headers={"X-Request-ID": "invalid request id"},
        )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "invalid request id"


def test_cors_allows_configured_origin_only() -> None:
    application = create_app(settings=settings(), database=FakeDatabase())
    with TestClient(application) as client:
        allowed = client.options(
            "/internal/v1/analysis/health/live",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        rejected = client.options(
            "/internal/v1/analysis/health/live",
            headers={
                "Origin": "https://untrusted.example",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == (
        "http://localhost:3000"
    )
    assert "access-control-allow-origin" not in rejected.headers


def test_settings_reject_wildcard_cors() -> None:
    try:
        ApiSettings(ALLEAD_ENGINE_CORS_ORIGINS="*")
    except ValueError as exc:
        assert "explicit" in str(exc)
    else:
        raise AssertionError("wildcard CORS must be rejected")


def test_readiness_uses_real_postgres_when_configured() -> None:
    database_url = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    real_settings = ApiSettings(
        ANALYSIS_DATABASE_URL=database_url,
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=2,
    )

    with TestClient(create_app(settings=real_settings)) as client:
        response = client.get("/internal/v1/analysis/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


