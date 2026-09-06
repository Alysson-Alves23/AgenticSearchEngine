from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg import Connection


@dataclass(frozen=True)
class PendingRun:
    run_id: UUID
    created_at: datetime
    normalizer: str
    normalizer_version: str


@dataclass(frozen=True)
class PendingRunCursor:
    created_at: datetime
    run_id: UUID


@dataclass(frozen=True)
class PendingRunPage:
    runs: tuple[PendingRun, ...]
    next_cursor: PendingRunCursor | None


class PendingRunRepository:
    """Discovers pending runs and provides process-scoped advisory claims."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def find_pending(
        self,
        registrations: Iterable[tuple[str, str, str, str]],
        *,
        limit: int = 100,
        after: PendingRunCursor | None = None,
    ) -> PendingRunPage:
        if limit < 1:
            raise ValueError("limit must be positive")

        registration_values = tuple(registrations)
        if not registration_values:
            return PendingRunPage(runs=(), next_cursor=None)

        values_sql = ", ".join(["(%s, %s, %s, %s)"] * len(registration_values))
        parameters: list[object] = [
            value
            for registration in registration_values
            for value in registration
        ]
        cursor_clause = ""
        if after is not None:
            cursor_clause = "AND (c.created_at, c.id) > (%s, %s)"
            parameters.extend([after.created_at, after.run_id])
        parameters.append(limit)

        query = f"""
            WITH registered_targets(
              provider, surface, normalizer, normalizer_version
            ) AS (VALUES {values_sql}),
            capture_runs AS (
              SELECT
                r.id,
                r.created_at,
                r.record #>> '{{snapshot,target,provider}}' AS provider,
                r.record #>> '{{snapshot,target,surface}}' AS surface
              FROM public.probe_runs AS r
            )
            SELECT
              c.id,
              c.created_at,
              COALESCE(t.normalizer, 'unsupported') AS normalizer,
              COALESCE(t.normalizer_version, '0') AS normalizer_version
            FROM capture_runs AS c
            LEFT JOIN registered_targets AS t
              ON t.provider = c.provider
             AND t.surface = c.surface
            WHERE NOT EXISTS (
              SELECT 1
              FROM analysis.probe_normalizations AS n
              WHERE n.run_id = c.id
                AND n.normalizer = COALESCE(t.normalizer, 'unsupported')
                AND n.normalizer_version = COALESCE(t.normalizer_version, '0')
            )
            {cursor_clause}
            ORDER BY c.created_at, c.id
            LIMIT %s
        """

        with self._connect() as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            with connection.cursor() as cursor:
                cursor.execute(query, parameters)
                rows = cursor.fetchall()

        runs = tuple(PendingRun(*row) for row in rows)
        next_cursor = None
        if len(runs) == limit:
            last = runs[-1]
            next_cursor = PendingRunCursor(last.created_at, last.run_id)
        return PendingRunPage(runs=runs, next_cursor=next_cursor)

    @contextmanager
    def claim(
        self,
        run_id: UUID,
        normalizer: str,
        normalizer_version: str,
    ) -> Iterator[bool]:
        connection = self._connect()
        claimed = False
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT pg_try_advisory_lock(
                      hashtextextended(%s, 0)
                    )
                    """,
                    (f"{run_id}:{normalizer}:{normalizer_version}",),
                )
                lock_row = cursor.fetchone()
                if lock_row is None:
                    raise RuntimeError("Advisory lock query returned no row")
                claimed = bool(lock_row[0])
            connection.commit()
            yield claimed
            if claimed:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
                        (f"{run_id}:{normalizer}:{normalizer_version}",),
                    )
                connection.commit()
        finally:
            connection.close()
