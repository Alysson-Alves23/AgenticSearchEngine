from __future__ import annotations

import re
from collections.abc import Sequence
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import orjson
from psycopg.types.json import Jsonb

from agent_visibility_analysis.jobs.model import (
    AnalysisBatch,
    AnalysisBatchItem,
    AnalysisItemClaim,
    AnalysisJobState,
)
from agent_visibility_analysis.persistence import ConnectionFactory
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
)


class AnalysisBatchConflictError(RuntimeError):
    """An idempotency key was reused for a different batch request."""


class AnalysisBatchInputError(ValueError):
    """The batch references missing or inconsistent immutable input."""


class AnalysisLeaseLostError(RuntimeError):
    """A worker tried to mutate an item after losing its lease."""


class AnalysisBatchRepository:
    """Short-transaction coordination for durable analysis work."""

    def __init__(self, connect: ConnectionFactory) -> None:
        self._connect = connect

    def create_batch(
        self,
        *,
        idempotency_key: str,
        run_ids: Sequence[UUID],
        context_reference: AnalysisContextReference,
        analysis_profile: AnalysisPipelineProfile,
        resolved_profile_sha256: str,
        max_attempts: int = 3,
    ) -> AnalysisBatch:
        key = idempotency_key.strip()
        if not key or len(key) > 200:
            raise AnalysisBatchInputError(
                "idempotency_key must contain between 1 and 200 characters"
            )
        unique_run_ids = tuple(sorted(set(run_ids), key=str))
        if not unique_run_ids or len(unique_run_ids) > 1000:
            raise AnalysisBatchInputError("run_ids must contain 1 to 1000 unique Runs")
        if len(unique_run_ids) != len(run_ids):
            raise AnalysisBatchInputError("run_ids must not contain duplicates")
        if not 1 <= max_attempts <= 20:
            raise AnalysisBatchInputError("max_attempts must be between 1 and 20")
        if re.fullmatch(r"[0-9a-f]{64}", resolved_profile_sha256) is None:
            raise AnalysisBatchInputError("resolved_profile_sha256 must be SHA-256")

        profile_document = analysis_profile.model_dump(mode="json")
        request_document = {
            "run_ids": [str(run_id) for run_id in unique_run_ids],
            "context_id": str(context_reference.context_id),
            "context_sha256": context_reference.context_sha256,
            "analysis_profile": profile_document,
            "resolved_profile_sha256": resolved_profile_sha256,
            "max_attempts": max_attempts,
        }
        request_sha256 = sha256(
            orjson.dumps(request_document, option=orjson.OPT_SORT_KEYS)
        ).hexdigest()
        batch_id = uuid4()

        with self._connect() as connection, connection.cursor() as cursor:
            self._validate_inputs(cursor, unique_run_ids, context_reference)
            cursor.execute(
                """
                INSERT INTO analysis.analysis_batches (
                  id, idempotency_key, request_sha256,
                  context_id, context_sha256,
                  analysis_profile, resolved_profile_sha256,
                  state, total_items
                ) VALUES (
                  %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s
                )
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING id
                """,
                (
                    batch_id,
                    key,
                    request_sha256,
                    context_reference.context_id,
                    context_reference.context_sha256,
                    Jsonb(profile_document),
                    resolved_profile_sha256,
                    len(unique_run_ids),
                ),
            )
            inserted = cursor.fetchone()
            if inserted is None:
                cursor.execute(
                    """
                    SELECT request_sha256
                    FROM analysis.analysis_batches
                    WHERE idempotency_key = %s
                    """,
                    (key,),
                )
                existing = cursor.fetchone()
                if existing is None:
                    raise RuntimeError("Analysis batch conflict disappeared")
                if existing[0] != request_sha256:
                    raise AnalysisBatchConflictError(
                        "Idempotency key already belongs to another batch request"
                    )
                return self._find_batch(cursor, idempotency_key=key)

            cursor.executemany(
                """
                INSERT INTO analysis.analysis_batch_items (
                  id, batch_id, run_id, state, max_attempts
                ) VALUES (%s, %s, %s, 'PENDING', %s)
                """,
                [
                    (uuid4(), batch_id, run_id, max_attempts)
                    for run_id in unique_run_ids
                ],
            )
            return self._find_batch(cursor, batch_id=batch_id)

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None:
        with self._connect() as connection, connection.cursor() as cursor:
            return self._find_batch_optional(cursor, batch_id=batch_id)

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, batch_id, run_id, state,
                       attempt_count, max_attempts, available_at,
                       lease_token, lease_owner, lease_expires_at, heartbeat_at,
                       last_error_code, last_error_summary,
                       consolidated_analysis_id,
                       created_at, started_at, finished_at, updated_at
                FROM analysis.analysis_batch_items
                WHERE batch_id = %s
                ORDER BY created_at, id
                """,
                (batch_id,),
            )
            return tuple(self._item(row) for row in cursor.fetchall())

    def claim_next(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 120,
        batch_id: UUID | None = None,
    ) -> AnalysisItemClaim | None:
        owner = worker_id.strip()
        if not owner or len(owner) > 200:
            raise ValueError("worker_id must contain between 1 and 200 characters")
        if not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 1 and 3600")
        lease_token = uuid4()

        with self._connect() as connection, connection.cursor() as cursor:
            recovered_batches = self._recover_expired(cursor)
            self._refresh_batches(cursor, recovered_batches)
            cursor.execute(
                """
                SELECT i.id
                FROM analysis.analysis_batch_items AS i
                JOIN analysis.analysis_batches AS b ON b.id = i.batch_id
                WHERE i.state IN ('PENDING', 'RETRYABLE_FAILED')
                  AND i.available_at <= clock_timestamp()
                  AND i.attempt_count < i.max_attempts
                  AND b.state NOT IN ('SUCCEEDED', 'FAILED')
                  AND (%s::uuid IS NULL OR i.batch_id = %s)
                ORDER BY i.available_at, i.created_at, i.id
                FOR UPDATE OF i SKIP LOCKED
                LIMIT 1
                """,
                (batch_id, batch_id),
            )
            candidate = cursor.fetchone()
            if candidate is None:
                return None
            cursor.execute(
                """
                UPDATE analysis.analysis_batch_items
                SET state = 'RUNNING',
                    attempt_count = attempt_count + 1,
                    lease_token = %s,
                    lease_owner = %s,
                    lease_expires_at = clock_timestamp()
                      + (%s * interval '1 second'),
                    heartbeat_at = clock_timestamp(),
                    started_at = COALESCE(started_at, clock_timestamp()),
                    finished_at = NULL,
                    updated_at = clock_timestamp()
                WHERE id = %s
                RETURNING batch_id
                """,
                (lease_token, owner, lease_seconds, candidate[0]),
            )
            updated = cursor.fetchone()
            if updated is None:
                raise RuntimeError("Claimed analysis item disappeared")
            batch_id = updated[0]
            cursor.execute(
                """
                UPDATE analysis.analysis_batches
                SET state = 'RUNNING',
                    started_at = COALESCE(started_at, clock_timestamp()),
                    finished_at = NULL
                WHERE id = %s
                """,
                (batch_id,),
            )
            cursor.execute(
                """
                SELECT i.id, i.batch_id, i.run_id,
                       i.attempt_count, i.max_attempts,
                       i.lease_token, i.lease_owner, i.lease_expires_at,
                       b.context_id, b.context_sha256,
                       b.analysis_profile, b.resolved_profile_sha256
                FROM analysis.analysis_batch_items AS i
                JOIN analysis.analysis_batches AS b ON b.id = i.batch_id
                WHERE i.id = %s
                """,
                (candidate[0],),
            )
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("Claimed analysis item could not be read")
            return self._claim(row)

    def heartbeat(
        self,
        claim: AnalysisItemClaim,
        *,
        lease_seconds: int = 120,
    ) -> AnalysisItemClaim:
        if not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 1 and 3600")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE analysis.analysis_batch_items
                SET heartbeat_at = clock_timestamp(),
                    lease_expires_at = clock_timestamp()
                      + (%s * interval '1 second'),
                    updated_at = clock_timestamp()
                WHERE id = %s
                  AND state = 'RUNNING'
                  AND lease_token = %s
                  AND lease_expires_at > clock_timestamp()
                RETURNING lease_expires_at
                """,
                (lease_seconds, claim.item_id, claim.lease_token),
            )
            row = cursor.fetchone()
        if row is None:
            raise AnalysisLeaseLostError("Analysis item lease is no longer owned")
        return claim.model_copy(update={"lease_expires_at": row[0]})

    def complete(
        self,
        claim: AnalysisItemClaim,
        *,
        consolidated_analysis_id: UUID,
    ) -> AnalysisBatch:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1
                FROM analysis.probe_analyses AS a
                JOIN analysis.analysis_batch_items AS i ON i.id = %s
                JOIN analysis.analysis_batches AS b ON b.id = i.batch_id
                WHERE a.id = %s
                  AND a.analysis_type = 'consolidated_probe'
                  AND a.run_id = i.run_id
                  AND a.context_id = b.context_id
                  AND a.context_sha256 = b.context_sha256
                """,
                (claim.item_id, consolidated_analysis_id),
            )
            if cursor.fetchone() is None:
                raise AnalysisBatchInputError(
                    "Consolidated analysis does not match the claimed item"
                )
            cursor.execute(
                """
                UPDATE analysis.analysis_batch_items
                SET state = 'SUCCEEDED',
                    lease_token = NULL,
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    heartbeat_at = NULL,
                    last_error_code = NULL,
                    last_error_summary = NULL,
                    consolidated_analysis_id = %s,
                    finished_at = clock_timestamp(),
                    updated_at = clock_timestamp()
                WHERE id = %s
                  AND state = 'RUNNING'
                  AND lease_token = %s
                  AND lease_expires_at > clock_timestamp()
                RETURNING batch_id
                """,
                (consolidated_analysis_id, claim.item_id, claim.lease_token),
            )
            row = cursor.fetchone()
            if row is None:
                raise AnalysisLeaseLostError(
                    "Analysis item lease was lost before completion"
                )
            batch_id = row[0]
            self._refresh_batches(cursor, {batch_id})
            return self._find_batch(cursor, batch_id=batch_id)

    def fail(
        self,
        claim: AnalysisItemClaim,
        *,
        error_code: str,
        error_summary: str,
        retryable: bool,
        retry_delay_seconds: float = 0,
    ) -> AnalysisBatch:
        code = error_code.strip().upper()
        if not code or len(code) > 100:
            raise ValueError("error_code must contain between 1 and 100 characters")
        summary = " ".join(error_summary.split())[:1000]
        if not summary:
            summary = code
        if not 0 <= retry_delay_seconds <= 86400:
            raise ValueError("retry_delay_seconds must be between 0 and 86400")

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT batch_id, attempt_count, max_attempts
                FROM analysis.analysis_batch_items
                WHERE id = %s
                  AND state = 'RUNNING'
                  AND lease_token = %s
                  AND lease_expires_at > clock_timestamp()
                FOR UPDATE
                """,
                (claim.item_id, claim.lease_token),
            )
            current = cursor.fetchone()
            if current is None:
                raise AnalysisLeaseLostError(
                    "Analysis item lease was lost before failure recording"
                )
            batch_id, attempt_count, max_attempts = current
            will_retry = retryable and attempt_count < max_attempts
            next_state = (
                AnalysisJobState.RETRYABLE_FAILED
                if will_retry
                else AnalysisJobState.FAILED
            )
            cursor.execute(
                """
                UPDATE analysis.analysis_batch_items
                SET state = %s,
                    lease_token = NULL,
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    heartbeat_at = NULL,
                    last_error_code = %s,
                    last_error_summary = %s,
                    available_at = CASE
                      WHEN %s THEN clock_timestamp()
                        + (%s * interval '1 second')
                      ELSE available_at
                    END,
                    finished_at = CASE
                      WHEN %s THEN NULL
                      ELSE clock_timestamp()
                    END,
                    updated_at = clock_timestamp()
                WHERE id = %s
                """,
                (
                    next_state.value,
                    code,
                    summary,
                    will_retry,
                    retry_delay_seconds,
                    will_retry,
                    claim.item_id,
                ),
            )
            self._refresh_batches(cursor, {batch_id})
            return self._find_batch(cursor, batch_id=batch_id)

    @staticmethod
    def _validate_inputs(
        cursor: Any,
        run_ids: tuple[UUID, ...],
        context_reference: AnalysisContextReference,
    ) -> None:
        cursor.execute(
            """
            SELECT 1
            FROM analysis.analysis_contexts
            WHERE id = %s AND document_sha256 = %s
            """,
            (context_reference.context_id, context_reference.context_sha256),
        )
        if cursor.fetchone() is None:
            raise AnalysisBatchInputError("Analysis context reference does not exist")
        cursor.execute(
            "SELECT id FROM public.probe_runs WHERE id = ANY(%s)",
            (list(run_ids),),
        )
        found = {row[0] for row in cursor.fetchall()}
        missing = set(run_ids) - found
        if missing:
            raise AnalysisBatchInputError(
                "Capture Runs do not exist: "
                + ", ".join(sorted(str(run_id) for run_id in missing))
            )

    @staticmethod
    def _recover_expired(cursor: Any) -> set[UUID]:
        cursor.execute(
            """
            WITH expired AS (
              SELECT id
              FROM analysis.analysis_batch_items
              WHERE state = 'RUNNING'
                AND lease_expires_at <= clock_timestamp()
              ORDER BY lease_expires_at, id
              FOR UPDATE SKIP LOCKED
              LIMIT 100
            )
            UPDATE analysis.analysis_batch_items AS item
            SET state = CASE
                  WHEN item.attempt_count < item.max_attempts
                    THEN 'RETRYABLE_FAILED'
                  ELSE 'FAILED'
                END,
                lease_token = NULL,
                lease_owner = NULL,
                lease_expires_at = NULL,
                heartbeat_at = NULL,
                last_error_code = 'LEASE_EXPIRED',
                last_error_summary = 'Worker lease expired before completion',
                available_at = clock_timestamp(),
                finished_at = CASE
                  WHEN item.attempt_count < item.max_attempts THEN NULL
                  ELSE clock_timestamp()
                END,
                updated_at = clock_timestamp()
            FROM expired
            WHERE item.id = expired.id
            RETURNING item.batch_id
            """
        )
        return {row[0] for row in cursor.fetchall()}

    @staticmethod
    def _refresh_batches(cursor: Any, batch_ids: set[UUID]) -> None:
        for batch_id in batch_ids:
            cursor.execute(
                """
                WITH counts AS (
                  SELECT
                    count(*) FILTER (WHERE state = 'SUCCEEDED') AS succeeded,
                    count(*) FILTER (WHERE state = 'FAILED') AS failed,
                    count(*) FILTER (WHERE state = 'RUNNING') AS running,
                    count(*) FILTER (WHERE state = 'RETRYABLE_FAILED') AS retryable,
                    count(*) FILTER (WHERE state = 'PENDING') AS pending,
                    count(*) AS total
                  FROM analysis.analysis_batch_items
                  WHERE batch_id = %s
                )
                UPDATE analysis.analysis_batches AS batch
                SET succeeded_items = counts.succeeded,
                    failed_items = counts.failed,
                    state = CASE
                      WHEN counts.succeeded = counts.total THEN 'SUCCEEDED'
                      WHEN counts.running > 0 THEN 'RUNNING'
                      WHEN counts.retryable > 0 THEN 'RETRYABLE_FAILED'
                      WHEN counts.pending > 0 THEN 'PENDING'
                      ELSE 'FAILED'
                    END,
                    finished_at = CASE
                      WHEN counts.succeeded = counts.total
                        OR (counts.running = 0
                            AND counts.retryable = 0
                            AND counts.pending = 0)
                        THEN clock_timestamp()
                      ELSE NULL
                    END
                FROM counts
                WHERE batch.id = %s
                """,
                (batch_id, batch_id),
            )

    def _find_batch(
        self,
        cursor: Any,
        *,
        batch_id: UUID | None = None,
        idempotency_key: str | None = None,
    ) -> AnalysisBatch:
        batch = self._find_batch_optional(
            cursor,
            batch_id=batch_id,
            idempotency_key=idempotency_key,
        )
        if batch is None:
            raise RuntimeError("Analysis batch disappeared")
        return batch

    @staticmethod
    def _find_batch_optional(
        cursor: Any,
        *,
        batch_id: UUID | None = None,
        idempotency_key: str | None = None,
    ) -> AnalysisBatch | None:
        if (batch_id is None) == (idempotency_key is None):
            raise ValueError("Select an analysis batch by exactly one identity")
        column = "id" if batch_id is not None else "idempotency_key"
        value: UUID | str = batch_id if batch_id is not None else idempotency_key or ""
        cursor.execute(
            f"""
            SELECT id, idempotency_key, request_sha256,
                   context_id, context_sha256,
                   analysis_profile, resolved_profile_sha256,
                   state, total_items, succeeded_items, failed_items,
                   created_at, started_at, finished_at
            FROM analysis.analysis_batches
            WHERE {column} = %s
            """,
            (value,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return AnalysisBatch(
            id=row[0],
            idempotency_key=row[1],
            request_sha256=row[2],
            context_reference=AnalysisContextReference(
                context_id=row[3],
                context_sha256=row[4],
            ),
            analysis_profile=AnalysisPipelineProfile.model_validate(row[5]),
            resolved_profile_sha256=row[6],
            state=AnalysisJobState(row[7]),
            total_items=row[8],
            succeeded_items=row[9],
            failed_items=row[10],
            created_at=row[11],
            started_at=row[12],
            finished_at=row[13],
        )

    @staticmethod
    def _claim(row: tuple[Any, ...]) -> AnalysisItemClaim:
        return AnalysisItemClaim(
            item_id=row[0],
            batch_id=row[1],
            run_id=row[2],
            attempt_count=row[3],
            max_attempts=row[4],
            lease_token=row[5],
            lease_owner=row[6],
            lease_expires_at=row[7],
            context_reference=AnalysisContextReference(
                context_id=row[8],
                context_sha256=row[9],
            ),
            analysis_profile=AnalysisPipelineProfile.model_validate(row[10]),
            resolved_profile_sha256=row[11],
        )

    @staticmethod
    def _item(row: tuple[Any, ...]) -> AnalysisBatchItem:
        return AnalysisBatchItem(
            id=row[0],
            batch_id=row[1],
            run_id=row[2],
            state=AnalysisJobState(row[3]),
            attempt_count=row[4],
            max_attempts=row[5],
            available_at=row[6],
            lease_token=row[7],
            lease_owner=row[8],
            lease_expires_at=row[9],
            heartbeat_at=row[10],
            last_error_code=row[11],
            last_error_summary=row[12],
            consolidated_analysis_id=row[13],
            created_at=row[14],
            started_at=row[15],
            finished_at=row[16],
            updated_at=row[17],
        )


__all__ = [
    "AnalysisBatchConflictError",
    "AnalysisBatchInputError",
    "AnalysisBatchRepository",
    "AnalysisLeaseLostError",
]
