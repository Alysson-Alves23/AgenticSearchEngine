from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from agent_visibility_analysis.metrics.model import (
    MetricSnapshot,
    canonical_document_sha256,
)
from agent_visibility_analysis.persistence import ConnectionFactory


@dataclass(frozen=True)
class PersistedMetricSnapshot:
    id: UUID
    metric_set: str
    schema_version: str
    calculator: str
    calculator_version: str
    scope_sha256: str
    document: dict[str, Any]
    document_sha256: str
    created_at: datetime


class MetricSnapshotRepository:
    """Append-only persistence for aggregate metric snapshots."""

    def __init__(self, connect: ConnectionFactory) -> None:
        self._connect = connect

    def save(self, snapshot: MetricSnapshot) -> UUID:
        document = snapshot.model_dump(mode="json")
        document_sha256 = canonical_document_sha256(snapshot)
        snapshot_id = uuid4()

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    INSERT INTO analysis.metric_snapshots (
                      id,
                      metric_set,
                      schema_version,
                      calculator,
                      calculator_version,
                      scope_sha256,
                      document,
                      document_sha256
                    ) VALUES (
                      %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (scope_sha256, document_sha256)
                    DO NOTHING
                    RETURNING id
                    """,
                (
                    snapshot_id,
                    snapshot.metric_set,
                    snapshot.schema_version,
                    snapshot.calculator,
                    snapshot.calculator_version,
                    snapshot.scope_sha256,
                    Jsonb(document),
                    document_sha256,
                ),
            )
            inserted = cursor.fetchone()
            if inserted is not None:
                return inserted[0]

            cursor.execute(
                """
                    SELECT id
                    FROM analysis.metric_snapshots
                    WHERE scope_sha256 = %s
                      AND document_sha256 = %s
                    """,
                (snapshot.scope_sha256, document_sha256),
            )
            existing = cursor.fetchone()

        if existing is None:
            raise RuntimeError(
                "Metric snapshot conflict disappeared before it could be read"
            )
        return existing[0]

    def find_by_scope(self, scope_hash: str) -> PersistedMetricSnapshot | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM analysis.metric_snapshots WHERE scope_sha256 = %s LIMIT 2",
                (scope_hash,),
            )
            rows = cursor.fetchall()
        if len(rows) > 1:
            raise ValueError("Conflicting metric documents for one calculator scope")
        return self.find(rows[0][0]) if rows else None

    def find(self, snapshot_id: UUID) -> PersistedMetricSnapshot | None:
        """Return one persisted snapshot without recomputing its metrics."""

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    SELECT
                      id,
                      metric_set,
                      schema_version,
                      calculator,
                      calculator_version,
                      scope_sha256,
                      document,
                      document_sha256,
                      created_at
                    FROM analysis.metric_snapshots
                    WHERE id = %s
                    """,
                (snapshot_id,),
            )
            row = cursor.fetchone()

        if row is None:
            return None
        if not isinstance(row[6], dict):
            raise TypeError("Persisted metric document is not an object")
        return PersistedMetricSnapshot(
            id=row[0],
            metric_set=row[1],
            schema_version=row[2],
            calculator=row[3],
            calculator_version=row[4],
            scope_sha256=row[5],
            document=row[6],
            document_sha256=row[7],
            created_at=row[8],
        )


__all__ = ["MetricSnapshotRepository", "PersistedMetricSnapshot"]
