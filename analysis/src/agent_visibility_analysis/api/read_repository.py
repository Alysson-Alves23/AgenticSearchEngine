from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from agent_visibility_analysis.api.database import Database
from agent_visibility_analysis.api.pagination import SnapshotCursor
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.probe_analysis.repository import (
    PersistedProbeAnalysis,
)


@dataclass(frozen=True)
class PersistedMetricSnapshotPage:
    items: tuple[PersistedMetricSnapshot, ...]
    has_more: bool


class ReadRepositoryDataError(RuntimeError):
    """A database row violates the stable read repository shape."""


class DashboardReadRepository:
    """Parameterized batch reads for one explicit dashboard snapshot scope."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def find_metric_snapshot(
        self,
        snapshot_id: UUID,
    ) -> PersistedMetricSnapshot | None:
        with self._database.connection() as connection:
            row = connection.execute(
                """
                SELECT
                  id, metric_set, schema_version, calculator,
                  calculator_version, scope_sha256, document,
                  document_sha256, created_at
                FROM analysis.metric_snapshots
                WHERE id = %s
                """,
                (snapshot_id,),
            ).fetchone()
        return self._metric_snapshot(row)

    def list_metric_snapshots(
        self,
        *,
        limit: int,
        cursor: SnapshotCursor | None,
    ) -> PersistedMetricSnapshotPage:
        parameters: tuple[object, ...]
        if cursor is None:
            query = """
                SELECT
                  id, metric_set, schema_version, calculator,
                  calculator_version, scope_sha256, document,
                  document_sha256, created_at
                FROM analysis.metric_snapshots
                ORDER BY created_at DESC, id DESC
                LIMIT %s
            """
            parameters = (limit + 1,)
        else:
            query = """
                SELECT
                  id, metric_set, schema_version, calculator,
                  calculator_version, scope_sha256, document,
                  document_sha256, created_at
                FROM analysis.metric_snapshots
                WHERE (created_at, id) < (%s, %s)
                ORDER BY created_at DESC, id DESC
                LIMIT %s
            """
            parameters = (cursor.created_at, cursor.snapshot_id, limit + 1)
        with self._database.connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return PersistedMetricSnapshotPage(
            items=tuple(
                snapshot
                for row in rows[:limit]
                if (snapshot := self._metric_snapshot(row)) is not None
            ),
            has_more=len(rows) > limit,
        )

    def find_many_analyses(
        self,
        analysis_ids: list[UUID],
    ) -> dict[UUID, PersistedProbeAnalysis]:
        if not analysis_ids:
            return {}
        with self._database.connection() as connection:
            rows = connection.execute(
                """
                SELECT
                  id, run_id, normalization_id, analysis_type,
                  schema_version, normalization_status, analyzer,
                  analyzer_version, judge, judge_version, provider,
                  requested_model, reported_model, prompt_version,
                  execution_key, document, document_sha256, created_at
                FROM analysis.probe_analyses
                WHERE id = ANY(%s::uuid[])
                """,
                (analysis_ids,),
            ).fetchall()
        result: dict[UUID, PersistedProbeAnalysis] = {}
        for row in rows:
            persisted = self._probe_analysis(row)
            if persisted.id in result:
                raise ReadRepositoryDataError(
                    "Database returned a duplicate analysis ID"
                )
            result[persisted.id] = persisted
        return result

    @staticmethod
    def _metric_snapshot(
        row: tuple[Any, ...] | None,
    ) -> PersistedMetricSnapshot | None:
        if row is None:
            return None
        document = row[6]
        if not isinstance(document, dict):
            raise ReadRepositoryDataError(
                "Persisted metric snapshot document is not an object"
            )
        return PersistedMetricSnapshot(
            id=row[0],
            metric_set=row[1],
            schema_version=row[2],
            calculator=row[3],
            calculator_version=row[4],
            scope_sha256=row[5],
            document=document,
            document_sha256=row[7],
            created_at=row[8],
        )

    @staticmethod
    def _probe_analysis(row: tuple[Any, ...]) -> PersistedProbeAnalysis:
        document = row[15]
        if not isinstance(document, dict):
            raise ReadRepositoryDataError(
                "Persisted analysis document is not an object"
            )
        return PersistedProbeAnalysis(
            id=row[0],
            run_id=row[1],
            normalization_id=row[2],
            analysis_type=row[3],
            schema_version=row[4],
            normalization_status=row[5],
            analyzer=row[6],
            analyzer_version=row[7],
            judge=row[8],
            judge_version=row[9],
            provider=row[10],
            requested_model=row[11],
            reported_model=row[12],
            prompt_version=row[13],
            execution_key=row[14],
            document=document,
            document_sha256=row[16],
            created_at=row[17],
        )


__all__ = [
    "DashboardReadRepository",
    "PersistedMetricSnapshotPage",
    "ReadRepositoryDataError",
]
