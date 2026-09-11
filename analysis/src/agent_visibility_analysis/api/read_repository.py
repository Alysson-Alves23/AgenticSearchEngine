from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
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


@dataclass(frozen=True)
class PersistedNormalizationRead:
    id: UUID
    run_id: UUID
    status: str
    schema_version: str
    normalizer: str
    normalizer_version: str
    input_artifact_id: UUID | None
    input_sha256: str | None
    document: dict[str, Any]
    document_sha256: str
    created_at: datetime


@dataclass(frozen=True)
class CaptureRunRead:
    id: UUID
    outcome: str
    http_status: int | None
    started_at: datetime
    finished_at: datetime
    elapsed_ms: int | None
    query: str
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    record_sha256: str
    created_at: datetime


class AnalysisReadRepository:
    """Parameterized, bounded batch reads for analytical snapshot scopes."""

    MAX_IDS_PER_QUERY = 1_000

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
        unique_ids = list(dict.fromkeys(analysis_ids))
        if not unique_ids:
            return {}
        query = """
            SELECT
              id, run_id, normalization_id, context_id, context_sha256,
              analysis_type,
              schema_version, normalization_status, analyzer,
              analyzer_version, judge, judge_version, provider,
              requested_model, reported_model, prompt_version,
              execution_key, document, document_sha256, created_at
            FROM analysis.probe_analyses
            WHERE id = ANY(%s::uuid[])
        """
        rows: list[tuple[Any, ...]] = []
        with self._database.connection() as connection:
            for batch in self._batches(unique_ids):
                rows.extend(connection.execute(query, (batch,)).fetchall())
        result: dict[UUID, PersistedProbeAnalysis] = {}
        for row in rows:
            persisted = self._probe_analysis(row)
            if persisted.id in result:
                raise ReadRepositoryDataError(
                    "Database returned a duplicate analysis ID"
                )
            result[persisted.id] = persisted
        return result

    def find_many_normalizations(
        self,
        normalization_ids: list[UUID],
    ) -> dict[UUID, PersistedNormalizationRead]:
        unique_ids = list(dict.fromkeys(normalization_ids))
        if not unique_ids:
            return {}
        query = """
            SELECT
              id, run_id, status, schema_version, normalizer,
              normalizer_version, input_artifact_id, input_sha256,
              normalized_document, normalized_sha256, created_at
            FROM analysis.probe_normalizations
            WHERE id = ANY(%s::uuid[])
        """
        rows: list[tuple[Any, ...]] = []
        with self._database.connection() as connection:
            for batch in self._batches(unique_ids):
                rows.extend(connection.execute(query, (batch,)).fetchall())
        result: dict[UUID, PersistedNormalizationRead] = {}
        for row in rows:
            document = row[8]
            if not isinstance(document, dict):
                raise ReadRepositoryDataError(
                    "Persisted normalization document is not an object"
                )
            persisted = PersistedNormalizationRead(
                id=row[0],
                run_id=row[1],
                status=row[2],
                schema_version=row[3],
                normalizer=row[4],
                normalizer_version=row[5],
                input_artifact_id=row[6],
                input_sha256=row[7],
                document=document,
                document_sha256=row[9],
                created_at=row[10],
            )
            if persisted.id in result:
                raise ReadRepositoryDataError(
                    "Database returned a duplicate normalization ID"
                )
            result[persisted.id] = persisted
        return result

    def find_many_capture_runs(
        self,
        run_ids: list[UUID],
    ) -> dict[UUID, CaptureRunRead]:
        unique_ids = list(dict.fromkeys(run_ids))
        if not unique_ids:
            return {}
        query = """
            SELECT
              id, outcome, http_status, started_at, finished_at, elapsed_ms,
              record #>> '{snapshot,queryText}' AS query,
              record #>> '{snapshot,target,provider}' AS provider,
              record #>> '{snapshot,target,surface}' AS surface,
              record #>> '{snapshot,target,model}' AS requested_model,
              record ->> 'reported_model' AS reported_model,
              record_sha256, created_at,
              record ->> 'run_id' AS recorded_run_id
            FROM public.probe_runs
            WHERE id = ANY(%s::uuid[])
        """
        rows: list[tuple[Any, ...]] = []
        with self._database.connection() as connection:
            for batch in self._batches(unique_ids):
                rows.extend(connection.execute(query, (batch,)).fetchall())
        result: dict[UUID, CaptureRunRead] = {}
        for row in rows:
            if row[0] in result:
                raise ReadRepositoryDataError(
                    "Database returned a duplicate Capture run ID"
                )
            if not all(
                isinstance(value, str) and value
                for value in (row[6], row[7], row[8], row[9])
            ):
                raise ReadRepositoryDataError(
                    "Capture run snapshot is missing query or target fields"
                )
            if row[13] is not None and row[13] != str(row[0]):
                raise ReadRepositoryDataError(
                    "Capture record run_id differs from its storage row"
                )
            result[row[0]] = CaptureRunRead(
                id=row[0],
                outcome=row[1],
                http_status=row[2],
                started_at=row[3],
                finished_at=row[4],
                elapsed_ms=row[5],
                query=row[6],
                provider=row[7],
                surface=row[8],
                requested_model=row[9],
                reported_model=row[10],
                record_sha256=row[11],
                created_at=row[12],
            )
        return result

    @classmethod
    def _batches(cls, values: list[UUID]) -> Iterator[list[UUID]]:
        for start in range(0, len(values), cls.MAX_IDS_PER_QUERY):
            yield values[start : start + cls.MAX_IDS_PER_QUERY]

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
        document = row[17]
        if not isinstance(document, dict):
            raise ReadRepositoryDataError(
                "Persisted analysis document is not an object"
            )
        return PersistedProbeAnalysis(
            id=row[0],
            run_id=row[1],
            normalization_id=row[2],
            context_id=row[3],
            context_sha256=row[4],
            analysis_type=row[5],
            schema_version=row[6],
            normalization_status=row[7],
            analyzer=row[8],
            analyzer_version=row[9],
            judge=row[10],
            judge_version=row[11],
            provider=row[12],
            requested_model=row[13],
            reported_model=row[14],
            prompt_version=row[15],
            execution_key=row[16],
            document=document,
            document_sha256=row[18],
            created_at=row[19],
        )


__all__ = [
    "AnalysisReadRepository",
    "CaptureRunRead",
    "PersistedMetricSnapshotPage",
    "PersistedNormalizationRead",
    "ReadRepositoryDataError",
]
