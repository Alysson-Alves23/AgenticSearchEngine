from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from agent_visibility_analysis.api.read_repository import AnalysisReadRepository


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


class _Connection:
    def __init__(self) -> None:
        self.batches: list[list[UUID]] = []

    def execute(
        self,
        query: str,
        parameters: tuple[object, ...],
    ) -> _Result:
        del query
        batch = parameters[0]
        assert isinstance(batch, list)
        assert all(isinstance(value, UUID) for value in batch)
        self.batches.append(batch)
        return _Result([_analysis_row(value) for value in batch])


class _Database:
    def __init__(self) -> None:
        self.connection_instance = _Connection()

    @contextmanager
    def connection(self):
        yield self.connection_instance


def _analysis_row(analysis_id: UUID) -> tuple[Any, ...]:
    return (
        analysis_id,
        uuid4(),
        None,
        None,
        None,
        "entity_mention",
        "1.0",
        "NORMALIZED",
        "entity-mention",
        "1.0.0",
        None,
        None,
        None,
        None,
        None,
        None,
        "execution-key",
        {},
        "a" * 64,
        datetime.now(UTC),
    )


def test_analysis_reads_are_batched_and_deduplicate_ids() -> None:
    database = _Database()
    repository = AnalysisReadRepository(database)
    ids = [uuid4() for _ in range(1_001)]

    result = repository.find_many_analyses([*ids, ids[0]])

    assert set(result) == set(ids)
    assert [len(batch) for batch in database.connection_instance.batches] == [
        1_000,
        1,
    ]
