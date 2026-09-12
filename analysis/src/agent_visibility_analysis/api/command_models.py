from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from agent_visibility_analysis.jobs.model import (
    AnalysisBatch,
    AnalysisBatchItem,
    AnalysisJobState,
)
from agent_visibility_analysis.probe_analysis.pipeline import AnalysisPipelineProfile


class CreateAnalysisBatchRequest(BaseModel):
    external_execution_id: str = Field(min_length=1, max_length=200)
    analysis_context_id: UUID
    analysis_context_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_ids: list[UUID] = Field(min_length=1, max_length=1000)
    analysis_profile: AnalysisPipelineProfile = Field(
        default_factory=AnalysisPipelineProfile
    )
    max_attempts: int = Field(default=3, ge=1, le=20)

    @field_validator("external_execution_id")
    @classmethod
    def normalize_external_execution_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("external_execution_id must not be blank")
        return normalized

    @field_validator("run_ids")
    @classmethod
    def reject_duplicate_runs(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("run_ids must not contain duplicates")
        return value


class RetryAnalysisBatchRequest(BaseModel):
    external_execution_id: str = Field(min_length=1, max_length=200)

    @field_validator("external_execution_id")
    @classmethod
    def normalize_external_execution_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("external_execution_id must not be blank")
        return normalized


class AnalysisBatchResponse(BaseModel):
    analysis_batch_id: UUID
    external_execution_id: str
    status: AnalysisJobState
    total_items: int
    succeeded_items: int
    failed_items: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_domain(cls, batch: AnalysisBatch) -> AnalysisBatchResponse:
        return cls(
            analysis_batch_id=batch.id,
            external_execution_id=batch.idempotency_key,
            status=batch.state,
            total_items=batch.total_items,
            succeeded_items=batch.succeeded_items,
            failed_items=batch.failed_items,
            created_at=batch.created_at,
            started_at=batch.started_at,
            finished_at=batch.finished_at,
        )


class AnalysisBatchItemResponse(BaseModel):
    item_id: UUID
    run_id: UUID
    status: AnalysisJobState
    attempt_count: int
    max_attempts: int
    available_at: datetime
    last_error_code: str | None
    last_error_summary: str | None
    consolidated_analysis_id: UUID | None
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime

    @classmethod
    def from_domain(cls, item: AnalysisBatchItem) -> AnalysisBatchItemResponse:
        return cls(
            item_id=item.id,
            run_id=item.run_id,
            status=item.state,
            attempt_count=item.attempt_count,
            max_attempts=item.max_attempts,
            available_at=item.available_at,
            last_error_code=item.last_error_code,
            last_error_summary=item.last_error_summary,
            consolidated_analysis_id=item.consolidated_analysis_id,
            started_at=item.started_at,
            finished_at=item.finished_at,
            updated_at=item.updated_at,
        )


class AnalysisBatchDetailResponse(AnalysisBatchResponse):
    analysis_context_id: UUID
    analysis_context_sha256: str
    analysis_profile: AnalysisPipelineProfile
    resolved_profile_sha256: str
    items: list[AnalysisBatchItemResponse]

    @classmethod
    def from_batch(
        cls,
        batch: AnalysisBatch,
        items: tuple[AnalysisBatchItem, ...],
    ) -> AnalysisBatchDetailResponse:
        return cls(
            **AnalysisBatchResponse.from_domain(batch).model_dump(),
            analysis_context_id=batch.context_reference.context_id,
            analysis_context_sha256=batch.context_reference.context_sha256,
            analysis_profile=batch.analysis_profile,
            resolved_profile_sha256=batch.resolved_profile_sha256,
            items=[AnalysisBatchItemResponse.from_domain(item) for item in items],
        )


__all__ = [
    "AnalysisBatchDetailResponse",
    "AnalysisBatchItemResponse",
    "AnalysisBatchResponse",
    "CreateAnalysisBatchRequest",
    "RetryAnalysisBatchRequest",
]
