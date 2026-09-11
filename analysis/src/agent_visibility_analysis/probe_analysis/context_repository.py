from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import orjson
from psycopg import Connection
from psycopg.types.json import Jsonb

from agent_visibility_analysis.probe_analysis.model import AnalysisContext


@dataclass(frozen=True)
class PersistedAnalysisContext:
    id: UUID
    schema_version: str
    document: dict[str, Any]
    document_sha256: str
    created_at: datetime

    def as_analysis_context(self) -> AnalysisContext:
        return AnalysisContext.model_validate(
            {
                **self.document,
                "context_id": self.id,
                "context_sha256": self.document_sha256,
            }
        )


class AnalysisContextRepository:
    """Append-only, content-addressed storage for semantic context."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def save(self, context: AnalysisContext) -> PersistedAnalysisContext:
        document = self.document(context)
        document_sha256 = self.document_sha256(document)
        context_id = uuid4()

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO analysis.analysis_contexts (
                  id, schema_version, document, document_sha256
                ) VALUES (%s, %s, %s, %s)
                ON CONFLICT (document_sha256) DO NOTHING
                RETURNING id, schema_version, document,
                          document_sha256, created_at
                """,
                (
                    context_id,
                    context.schema_version,
                    Jsonb(document),
                    document_sha256,
                ),
            )
            row = cursor.fetchone()
            if row is None:
                cursor.execute(
                    """
                    SELECT id, schema_version, document,
                           document_sha256, created_at
                    FROM analysis.analysis_contexts
                    WHERE document_sha256 = %s
                    """,
                    (document_sha256,),
                )
                row = cursor.fetchone()

        if row is None:
            raise RuntimeError("Analysis context disappeared after conflict")
        return self._persisted(row)

    def find(self, context_id: UUID) -> PersistedAnalysisContext | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, schema_version, document,
                       document_sha256, created_at
                FROM analysis.analysis_contexts
                WHERE id = %s
                """,
                (context_id,),
            )
            row = cursor.fetchone()
        return None if row is None else self._persisted(row)

    @staticmethod
    def document(context: AnalysisContext) -> dict[str, Any]:
        document = context.model_dump(
            mode="json",
            exclude={"context_id", "context_sha256"},
        )
        if not isinstance(document, dict):
            raise TypeError("Analysis context document must be an object")
        return document

    @staticmethod
    def document_sha256(document: dict[str, Any]) -> str:
        return sha256(orjson.dumps(document, option=orjson.OPT_SORT_KEYS)).hexdigest()

    @staticmethod
    def _persisted(row: tuple[Any, ...]) -> PersistedAnalysisContext:
        if not isinstance(row[2], dict):
            raise TypeError("Persisted analysis context is not an object")
        return PersistedAnalysisContext(
            id=row[0],
            schema_version=row[1],
            document=row[2],
            document_sha256=row[3],
            created_at=row[4],
        )


__all__ = ["AnalysisContextRepository", "PersistedAnalysisContext"]
