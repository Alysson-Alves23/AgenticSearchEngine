from __future__ import annotations

from typing import Annotated, Protocol, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from agent_visibility_analysis.api.command_models import (
    AnalysisBatchDetailResponse,
    AnalysisBatchResponse,
    CreateAnalysisBatchRequest,
    RetryAnalysisBatchRequest,
)
from agent_visibility_analysis.api.errors import ApiError
from agent_visibility_analysis.api.internal_auth import require_internal_token
from agent_visibility_analysis.jobs.model import AnalysisBatch, AnalysisBatchItem
from agent_visibility_analysis.jobs.repository import (
    AnalysisBatchConflictError,
    AnalysisBatchInputError,
)
from agent_visibility_analysis.jobs.runtime import AnalysisRuntimeConfigurationError
from agent_visibility_analysis.jobs.worker import (
    AnalysisBatchNotFoundError,
    AnalysisBatchNotRetryableError,
)
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
)


class AnalysisBatchCommands(Protocol):
    def create_batch(
        self,
        *,
        idempotency_key: str,
        run_ids: list[UUID],
        context_reference: AnalysisContextReference,
        analysis_profile: AnalysisPipelineProfile,
        max_attempts: int = 3,
    ) -> AnalysisBatch: ...

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None: ...

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]: ...

    def retry_batch(
        self,
        *,
        batch_id: UUID,
        idempotency_key: str,
    ) -> AnalysisBatch: ...


class UnavailableAnalysisBatchCommands:
    def __init__(self, reason: str) -> None:
        self._reason = reason

    def _unavailable(self) -> AnalysisRuntimeConfigurationError:
        return AnalysisRuntimeConfigurationError(self._reason)

    def create_batch(self, **kwargs: object) -> AnalysisBatch:
        raise self._unavailable()

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None:
        raise self._unavailable()

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]:
        raise self._unavailable()

    def retry_batch(self, **kwargs: object) -> AnalysisBatch:
        raise self._unavailable()


def get_analysis_batch_commands(request: Request) -> AnalysisBatchCommands:
    return cast(AnalysisBatchCommands, request.app.state.analysis_batch_commands)


router = APIRouter(
    prefix="/internal/v1/analysis/batches",
    tags=["analysis-commands"],
    dependencies=[Depends(require_internal_token)],
)


@router.post(
    "",
    response_model=AnalysisBatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_batch(
    command: CreateAnalysisBatchRequest,
    service: Annotated[AnalysisBatchCommands, Depends(get_analysis_batch_commands)],
) -> AnalysisBatchResponse:
    try:
        batch = service.create_batch(
            idempotency_key=command.external_execution_id,
            run_ids=command.run_ids,
            context_reference=AnalysisContextReference(
                context_id=command.analysis_context_id,
                context_sha256=command.analysis_context_sha256,
            ),
            analysis_profile=command.analysis_profile,
            max_attempts=command.max_attempts,
        )
    except Exception as error:
        mapped = _api_error(error)
        if mapped is None:
            raise
        raise mapped from error
    return AnalysisBatchResponse.from_domain(batch)


@router.get("/{batch_id}", response_model=AnalysisBatchDetailResponse)
def get_batch(
    batch_id: UUID,
    service: Annotated[AnalysisBatchCommands, Depends(get_analysis_batch_commands)],
) -> AnalysisBatchDetailResponse:
    try:
        batch = service.find_batch(batch_id)
        if batch is None:
            raise AnalysisBatchNotFoundError(f"Analysis batch not found: {batch_id}")
        items = service.list_items(batch_id)
    except Exception as error:
        mapped = _api_error(error)
        if mapped is None:
            raise
        raise mapped from error
    return AnalysisBatchDetailResponse.from_batch(batch, items)


@router.post(
    "/{batch_id}/retry",
    response_model=AnalysisBatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_batch(
    batch_id: UUID,
    command: RetryAnalysisBatchRequest,
    service: Annotated[AnalysisBatchCommands, Depends(get_analysis_batch_commands)],
) -> AnalysisBatchResponse:
    try:
        batch = service.retry_batch(
            batch_id=batch_id,
            idempotency_key=command.external_execution_id,
        )
    except Exception as error:
        mapped = _api_error(error)
        if mapped is None:
            raise
        raise mapped from error
    return AnalysisBatchResponse.from_domain(batch)


def _api_error(error: Exception) -> ApiError | None:
    if isinstance(error, AnalysisRuntimeConfigurationError):
        return ApiError(
            status_code=503,
            code="analysis_runtime_unavailable",
            message="The analysis command runtime is unavailable",
        )
    if isinstance(error, AnalysisBatchNotFoundError):
        return ApiError(
            status_code=404,
            code="analysis_batch_not_found",
            message="Analysis batch was not found",
        )
    if isinstance(error, (AnalysisBatchConflictError, AnalysisBatchNotRetryableError)):
        return ApiError(
            status_code=409,
            code="analysis_batch_conflict",
            message="The analysis batch command conflicts with current state",
        )
    if isinstance(error, AnalysisBatchInputError):
        return ApiError(
            status_code=422,
            code="analysis_batch_input_invalid",
            message="The analysis batch input is invalid",
        )
    return None


__all__ = [
    "AnalysisBatchCommands",
    "UnavailableAnalysisBatchCommands",
    "router",
]
