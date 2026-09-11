from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field

from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
)


class AnalysisJobState(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    RETRYABLE_FAILED = "RETRYABLE_FAILED"
    FAILED = "FAILED"


class AnalysisBatch(BaseModel):
    id: UUID
    idempotency_key: str
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_reference: AnalysisContextReference
    analysis_profile: AnalysisPipelineProfile
    resolved_profile_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: AnalysisJobState
    total_items: int = Field(gt=0)
    succeeded_items: int = Field(ge=0)
    failed_items: int = Field(ge=0)
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class AnalysisBatchItem(BaseModel):
    id: UUID
    batch_id: UUID
    run_id: UUID
    state: AnalysisJobState
    attempt_count: int = Field(ge=0)
    max_attempts: int = Field(ge=1, le=20)
    available_at: datetime
    lease_token: UUID | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    heartbeat_at: datetime | None = None
    last_error_code: str | None = None
    last_error_summary: str | None = None
    consolidated_analysis_id: UUID | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime


class AnalysisItemClaim(BaseModel):
    item_id: UUID
    batch_id: UUID
    run_id: UUID
    attempt_count: int = Field(ge=1)
    max_attempts: int = Field(ge=1, le=20)
    lease_token: UUID
    lease_owner: str
    lease_expires_at: datetime
    context_reference: AnalysisContextReference
    analysis_profile: AnalysisPipelineProfile
    resolved_profile_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class AnalysisFailure(BaseModel):
    code: str
    summary: str
    retryable: bool


__all__ = [
    "AnalysisBatch",
    "AnalysisBatchItem",
    "AnalysisFailure",
    "AnalysisItemClaim",
    "AnalysisJobState",
]
