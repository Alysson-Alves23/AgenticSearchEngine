from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any, TypeAlias
from uuid import UUID, uuid4

import orjson
from psycopg import Connection
from psycopg.types.json import Jsonb

from agent_visibility_analysis.probe_analysis.model import (
    CitationAttributionAnalysis,
    ConsolidatedProbeAnalysis,
    PerceptionAnalysis,
    ProbeAnalysis,
    RankingAnalysis,
    RecommendationAnalysis,
)

AnalysisDocument: TypeAlias = (
    ProbeAnalysis
    | RecommendationAnalysis
    | PerceptionAnalysis
    | RankingAnalysis
    | CitationAttributionAnalysis
    | ConsolidatedProbeAnalysis
)


@dataclass(frozen=True)
class PersistedProbeAnalysis:
    id: UUID
    run_id: UUID
    normalization_id: UUID | None
    analysis_type: str
    schema_version: str
    normalization_status: str
    analyzer: str
    analyzer_version: str
    judge: str | None
    judge_version: str | None
    provider: str | None
    requested_model: str | None
    reported_model: str | None
    prompt_version: str | None
    execution_key: str
    document: dict[str, Any]
    document_sha256: str
    created_at: datetime
    context_id: UUID | None = None
    context_sha256: str | None = None


class ProbeAnalysisRepository:
    """Append-only persistence for versioned semantic analysis documents."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def save(
        self,
        analysis_type: str,
        analysis: AnalysisDocument,
    ) -> UUID:
        normalized_analysis_type = analysis_type.strip()
        if not normalized_analysis_type:
            raise ValueError("analysis_type must not be empty")
        expected_analysis_type = getattr(analysis, "ANALYSIS_TYPE", None)
        if normalized_analysis_type != expected_analysis_type:
            raise ValueError(
                "analysis_type does not match the analysis document: "
                f"expected {expected_analysis_type!r}, "
                f"got {normalized_analysis_type!r}"
            )
        if (analysis.context_id is None) != (analysis.context_sha256 is None):
            raise ValueError(
                "context_id and context_sha256 must both be set or both be null"
            )

        document = analysis.model_dump(mode="json")
        document_bytes = orjson.dumps(
            document,
            option=orjson.OPT_SORT_KEYS,
        )
        document_sha256 = sha256(document_bytes).hexdigest()
        judge = self._optional_text(analysis, "judge")
        judge_version = self._optional_text(analysis, "judge_version")
        provider = self._optional_text(analysis, "provider")
        requested_model = self._optional_text(analysis, "requested_model")
        reported_model = self._optional_text(analysis, "reported_model")
        prompt_version = self._optional_text(analysis, "prompt_version")
        execution_key = self._execution_key(
            analysis_type=normalized_analysis_type,
            analysis=analysis,
        )
        analysis_id = uuid4()

        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    INSERT INTO analysis.probe_analyses (
                      id,
                      run_id,
                      normalization_id,
                      context_id,
                      context_sha256,
                      analysis_type,
                      schema_version,
                      normalization_status,
                      analyzer,
                      analyzer_version,
                      judge,
                      judge_version,
                      provider,
                      requested_model,
                      reported_model,
                      prompt_version,
                      execution_key,
                      document,
                      document_sha256
                    ) VALUES (
                      %s, %s, %s, %s, %s, %s, %s, %s, %s,
                      %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (execution_key, document_sha256)
                    DO NOTHING
                    RETURNING id
                    """,
                (
                    analysis_id,
                    analysis.run_id,
                    analysis.normalization_id,
                    analysis.context_id,
                    analysis.context_sha256,
                    normalized_analysis_type,
                    analysis.schema_version,
                    analysis.normalization_status.value,
                    analysis.analyzer,
                    analysis.analyzer_version,
                    judge,
                    judge_version,
                    provider,
                    requested_model,
                    reported_model,
                    prompt_version,
                    execution_key,
                    Jsonb(document),
                    document_sha256,
                ),
            )
            inserted = cursor.fetchone()
            if inserted is not None:
                return inserted[0]

            cursor.execute(
                """
                    SELECT id, document_sha256
                    FROM analysis.probe_analyses
                    WHERE execution_key = %s
                      AND document_sha256 = %s
                    """,
                (execution_key, document_sha256),
            )
            existing = cursor.fetchone()

        if existing is None:
            raise RuntimeError("Analysis conflict disappeared before it could be read")
        return existing[0]

    def find(self, analysis_id: UUID) -> PersistedProbeAnalysis | None:
        """Return one persisted document without reinterpreting its semantics."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                    SELECT
                      id,
                      run_id,
                      normalization_id,
                      context_id,
                      context_sha256,
                      analysis_type,
                      schema_version,
                      normalization_status,
                      analyzer,
                      analyzer_version,
                      judge,
                      judge_version,
                      provider,
                      requested_model,
                      reported_model,
                      prompt_version,
                      execution_key,
                      document,
                      document_sha256,
                      created_at
                    FROM analysis.probe_analyses
                    WHERE id = %s
                    """,
                (analysis_id,),
            )
            row = cursor.fetchone()

        if row is None:
            return None
        if not isinstance(row[17], dict):
            raise TypeError("Persisted analysis document is not an object")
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
            document=row[17],
            document_sha256=row[18],
            created_at=row[19],
        )

    @staticmethod
    def _execution_key(
        *,
        analysis_type: str,
        analysis: AnalysisDocument,
    ) -> str:
        identity = {
            "run_id": str(analysis.run_id),
            "normalization_id": (
                str(analysis.normalization_id)
                if analysis.normalization_id is not None
                else None
            ),
            "context_sha256": analysis.context_sha256,
            "analysis_type": analysis_type,
            "schema_version": analysis.schema_version,
            "analyzer": analysis.analyzer,
            "analyzer_version": analysis.analyzer_version,
            "judge": ProbeAnalysisRepository._optional_text(analysis, "judge"),
            "judge_version": ProbeAnalysisRepository._optional_text(
                analysis, "judge_version"
            ),
            "provider": ProbeAnalysisRepository._optional_text(analysis, "provider"),
            "requested_model": ProbeAnalysisRepository._optional_text(
                analysis, "requested_model"
            ),
            "prompt_version": ProbeAnalysisRepository._optional_text(
                analysis, "prompt_version"
            ),
        }
        return sha256(orjson.dumps(identity, option=orjson.OPT_SORT_KEYS)).hexdigest()

    @staticmethod
    def _optional_text(
        analysis: AnalysisDocument,
        field_name: str,
    ) -> str | None:
        value: Any = getattr(analysis, field_name, None)
        if value is not None and not isinstance(value, str):
            raise TypeError(f"Analysis field {field_name} must be text")
        return value
