from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from agent_visibility_analysis.normalization.model import ProbeEvidence
from psycopg import Connection


class CaptureRunNotFoundError(LookupError):
    """Raised when Capture has not run with the requested ID."""


class CaptureEvidenceRepository:
    """Read-only translation from Capture rows to ProbeEvidence."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def get(self, run_id: UUID) -> ProbeEvidence:
        with self._connect() as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                      r.id,
                      r.record #>> '{snapshot,target,provider}' AS provider,
                      r.record #>> '{snapshot,target,surface}' AS surface,
                      r.record #>> '{snapshot,target,model}' AS requested_model,
                      r.record ->> 'reported_model' AS reported_model,
                      r.response_artifact_id,
                      a.sha256,
                      a.body,
                      r.outcome
                    FROM public.probe_runs AS r
                    LEFT JOIN public.probe_artifacts AS a
                      ON a.id = r.response_artifact_id
                     AND a.kind = 'RESPONSE'
                    WHERE r.id = %s
                    """,
                    (run_id,),
                )
                row = cursor.fetchone()

        if row is None:
            raise CaptureRunNotFoundError(f"Capture run not found: {run_id}")

        (
            persisted_run_id,
            provider,
            surface,
            requested_model,
            reported_model,
            response_artifact_id,
            response_sha256,
            response_body,
            outcome,
        ) = row
        return ProbeEvidence(
            run_id=persisted_run_id,
            provider=provider,
            surface=surface,
            requested_model=requested_model,
            reported_model=reported_model,
            response_artifact_id=response_artifact_id,
            response_sha256=response_sha256,
            response_body=response_body,
            outcome=outcome,
        )

    def query_text(self, run_id: UUID) -> str:
        """Read the immutable query snapshot used by the captured Run."""
        with self._connect() as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT r.record #>> '{snapshot,queryText}'
                    FROM public.probe_runs AS r
                    WHERE r.id = %s
                    """,
                    (run_id,),
                )
                row = cursor.fetchone()

        if row is None:
            raise CaptureRunNotFoundError(f"Capture run not found: {run_id}")
        query_text = row[0]
        if not isinstance(query_text, str) or not query_text.strip():
            raise ValueError(f"Capture run has no immutable query text: {run_id}")
        return query_text
