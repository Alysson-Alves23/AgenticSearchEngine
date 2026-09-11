from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import orjson
from agent_visibility_analysis.normalization.model import NormalizedProbe
from psycopg import Connection
from psycopg.types.json import Jsonb


class NormalizationConflictError(RuntimeError):
    """Raised when one versioned key maps to different normalized bytes."""


@dataclass(frozen=True)
class PersistedNormalization:
    id: UUID
    run_id: UUID
    normalizer: str
    normalizer_version: str
    document: dict[str, Any]
    normalized_sha256: str
    created_at: datetime

    def as_normalized_probe(self) -> NormalizedProbe:
        return NormalizedProbe.model_validate(self.document)


class NormalizationRepository:
    """Append-only persistence for versioned normalized probes."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def save(self, normalized: NormalizedProbe) -> UUID:
        document = normalized.model_dump(mode="json")
        document_bytes = orjson.dumps(document, option=orjson.OPT_SORT_KEYS)
        normalized_sha256 = sha256(document_bytes).hexdigest()
        normalization_id = uuid4()

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    INSERT INTO analysis.probe_normalizations (
                      id,
                      run_id,
                      status,
                      schema_version,
                      normalizer,
                      normalizer_version,
                      input_artifact_id,
                      input_sha256,
                      normalized_document,
                      normalized_sha256
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (run_id, normalizer, normalizer_version)
                    DO NOTHING
                    RETURNING id
                    """,
                (
                    normalization_id,
                    normalized.run_id,
                    normalized.status.value,
                    normalized.schema_version,
                    normalized.provenance.normalizer,
                    normalized.provenance.normalizer_version,
                    normalized.provenance.response_artifact_id,
                    normalized.provenance.response_sha256,
                    Jsonb(document),
                    normalized_sha256,
                ),
            )
            inserted = cursor.fetchone()
            if inserted is not None:
                return inserted[0]

            cursor.execute(
                """
                    SELECT id, normalized_sha256
                    FROM analysis.probe_normalizations
                    WHERE run_id = %s
                      AND normalizer = %s
                      AND normalizer_version = %s
                    """,
                (
                    normalized.run_id,
                    normalized.provenance.normalizer,
                    normalized.provenance.normalizer_version,
                ),
            )
            existing = cursor.fetchone()

        if existing is None:
            raise RuntimeError(
                "Normalization conflict disappeared before it could be read"
            )
        if existing[1] != normalized_sha256:
            raise NormalizationConflictError(
                "Existing normalization has different normalized_sha256"
            )
        return existing[0]

    def exists(
        self,
        run_id: UUID,
        normalizer: str,
        normalizer_version: str,
    ) -> bool:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    SELECT 1
                    FROM analysis.probe_normalizations
                    WHERE run_id = %s
                      AND normalizer = %s
                      AND normalizer_version = %s
                    LIMIT 1
                    """,
                (run_id, normalizer, normalizer_version),
            )
            return cursor.fetchone() is not None

    def find(
        self,
        run_id: UUID,
        normalizer: str,
        normalizer_version: str,
    ) -> PersistedNormalization | None:
        """Load one exact versioned normalization for deterministic reuse."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    SELECT id, run_id, normalizer, normalizer_version,
                           normalized_document, normalized_sha256, created_at
                    FROM analysis.probe_normalizations
                    WHERE run_id = %s
                      AND normalizer = %s
                      AND normalizer_version = %s
                    """,
                (run_id, normalizer, normalizer_version),
            )
            row = cursor.fetchone()

        if row is None:
            return None
        if not isinstance(row[4], dict):
            raise TypeError("Persisted normalized document is not an object")
        return PersistedNormalization(
            id=row[0],
            run_id=row[1],
            normalizer=row[2],
            normalizer_version=row[3],
            document=row[4],
            normalized_sha256=row[5],
            created_at=row[6],
        )
