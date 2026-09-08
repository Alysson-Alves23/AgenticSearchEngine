from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Any, Protocol

from psycopg import Connection
from psycopg_pool import ConnectionPool

from agent_visibility_analysis.api.config import ApiSettings


class Database(Protocol):
    def open(self) -> None: ...

    def close(self) -> None: ...

    def check(self) -> None: ...

    def connection(self) -> AbstractContextManager[Connection[Any]]: ...


class PsycopgDatabase:
    """Lifecycle owner for the bounded PostgreSQL connection pool."""

    def __init__(self, settings: ApiSettings) -> None:
        database_url = settings.database_url_value()
        if database_url is None:
            raise ValueError("ANALYSIS_DATABASE_URL is not configured")
        if settings.database_pool_min_size > settings.database_pool_max_size:
            raise ValueError("database pool min size cannot exceed max size")
        self._timeout_seconds = settings.database_pool_timeout_seconds
        self._pool = ConnectionPool(
            conninfo=database_url,
            min_size=settings.database_pool_min_size,
            max_size=settings.database_pool_max_size,
            timeout=settings.database_pool_timeout_seconds,
            open=False,
            name="allead-engine-analysis",
        )

    def open(self) -> None:
        self._pool.open(wait=False)

    def close(self) -> None:
        self._pool.close(timeout=self._timeout_seconds)

    def check(self) -> None:
        with self._pool.connection(timeout=self._timeout_seconds) as connection:
            row = connection.execute("SELECT 1").fetchone()
            if row != (1,):
                raise RuntimeError("PostgreSQL readiness check returned no row")

    @contextmanager
    def connection(self) -> Iterator[Connection[Any]]:
        with self._pool.connection(
            timeout=self._timeout_seconds
        ) as connection:
            yield connection


class UnconfiguredDatabase:
    """Keeps liveness available while surfacing missing DB configuration."""

    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def check(self) -> None:
        raise RuntimeError("Analysis database is not configured")

    @contextmanager
    def connection(self) -> Iterator[Connection[Any]]:
        raise RuntimeError("Analysis database is not configured")
        yield  # pragma: no cover


def build_database(settings: ApiSettings) -> Database:
    if settings.database_url_value() is None:
        return UnconfiguredDatabase()
    return PsycopgDatabase(settings)


__all__ = [
    "Database",
    "PsycopgDatabase",
    "UnconfiguredDatabase",
    "build_database",
]
