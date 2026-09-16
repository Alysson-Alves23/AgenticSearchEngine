from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
    PersistedAnalysisContext,
)
from agent_visibility_analysis.probe_analysis.model import AnalysisContext

CONTEXT_ID = UUID("40000000-0000-0000-0000-000000000081")
ENTITY_ID = UUID("50000000-0000-0000-0000-000000000081")
TOKEN = "analysis-test-token"
NOW = datetime(2026, 9, 12, tzinfo=UTC)


class _Database:
    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def check(self) -> None:
        return None


class _Contexts:
    def __init__(self) -> None:
        self.received: AnalysisContext | None = None

    def save(self, context: AnalysisContext) -> PersistedAnalysisContext:
        self.received = context
        document = AnalysisContextRepository.document(context)
        return PersistedAnalysisContext(
            id=CONTEXT_ID,
            schema_version=context.schema_version,
            document=document,
            document_sha256=AnalysisContextRepository.document_sha256(document),
            created_at=NOW,
        )


def _request() -> dict[str, Any]:
    return {
        "schema_version": "analysis-context/1.0",
        "language": "pt-BR",
        "entities": [
            {
                "entity_id": str(ENTITY_ID),
                "canonical_name": "ALLEAD",
                "aliases": ["Allead Engine"],
                "domains": ["allead.com.br"],
            }
        ],
    }


def _client(contexts: _Contexts, *, token: str | None = TOKEN) -> TestClient:
    return TestClient(
        create_app(
            settings=ApiSettings(
                ANALYSIS_DATABASE_URL=None,
                ANALYSIS_INTERNAL_TOKEN=token,
            ),
            database=_Database(),  # type: ignore[arg-type]
            analysis_context_commands=contexts,
        )
    )


def test_creates_content_addressed_context_from_typed_request() -> None:
    contexts = _Contexts()
    with _client(contexts) as client:
        response = client.post(
            "/internal/v1/analysis/contexts",
            json=_request(),
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "X-Request-ID": "context-command-81",
            },
        )

    assert response.status_code == 201
    assert response.headers["X-Request-ID"] == "context-command-81"
    assert response.json() == {
        "context_id": str(CONTEXT_ID),
        "schema_version": "analysis-context/1.0",
        "context_sha256": AnalysisContextRepository.document_sha256(
            AnalysisContextRepository.document(contexts.received)  # type: ignore[arg-type]
        ),
    }
    assert contexts.received is not None
    assert contexts.received.language == "pt-BR"
    assert contexts.received.entities[0].entity_id == ENTITY_ID
    assert contexts.received.context_id is None


def test_context_command_requires_auth_and_rejects_ambiguous_input() -> None:
    contexts = _Contexts()
    request = _request()
    request["unexpected"] = True
    request["entities"] = [request["entities"][0], request["entities"][0]]
    with _client(contexts) as client:
        missing_auth = client.post(
            "/internal/v1/analysis/contexts",
            json=_request(),
        )
        invalid = client.post(
            "/internal/v1/analysis/contexts",
            json=request,
            headers={"Authorization": f"Bearer {TOKEN}"},
        )

    assert missing_auth.status_code == 401
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "request_validation_error"
    assert contexts.received is None
