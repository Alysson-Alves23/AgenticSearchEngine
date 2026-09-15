from __future__ import annotations

from typing import Annotated, Protocol, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent_visibility_analysis.api.errors import ApiError
from agent_visibility_analysis.api.internal_auth import require_internal_token
from agent_visibility_analysis.metrics.model import MetricScope
from agent_visibility_analysis.metrics.repository import PersistedMetricSnapshot
from agent_visibility_analysis.metrics.service import MetricSourceNotFound


class CreateMetricSnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consolidated_analysis_ids: list[UUID] = Field(min_length=1, max_length=1000)

    @field_validator("consolidated_analysis_ids")
    @classmethod
    def distinct_ids(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("Duplicate consolidated IDs are not allowed")
        return value


class MetricSnapshotReference(BaseModel):
    metric_snapshot_id: UUID
    scope_sha256: str
    schema_version: str
    calculator: str
    calculator_version: str
    consolidated_analysis_ids: list[UUID]


class MetricCommands(Protocol):
    def create(self, scope: MetricScope) -> PersistedMetricSnapshot: ...


def get_commands(request: Request) -> MetricCommands:
    service = request.app.state.metric_snapshot_commands
    if service is None:
        raise ApiError(status_code=503, code="analysis_runtime_unavailable",
                       message="Metric snapshot runtime is unavailable")
    return cast(MetricCommands, service)


router = APIRouter(prefix="/internal/v1/analysis/metric-snapshots",
                   tags=["analysis-commands"], dependencies=[Depends(require_internal_token)])


@router.post("", response_model=MetricSnapshotReference, status_code=201)
def create_metric_snapshot(
    command: CreateMetricSnapshotRequest,
    service: Annotated[MetricCommands, Depends(get_commands)],
) -> MetricSnapshotReference:
    try:
        persisted = service.create(MetricScope(
            consolidated_analysis_ids=command.consolidated_analysis_ids))
    except MetricSourceNotFound as error:
        raise ApiError(status_code=404, code="metric_source_not_found",
                       message="An explicit metric source does not exist") from error
    except ValueError as error:
        raise ApiError(status_code=422, code="invalid_metric_scope",
                       message="The explicit metric scope is invalid") from error
    return MetricSnapshotReference(
        metric_snapshot_id=persisted.id, scope_sha256=persisted.scope_sha256,
        schema_version=persisted.schema_version, calculator=persisted.calculator,
        calculator_version=persisted.calculator_version,
        consolidated_analysis_ids=sorted(command.consolidated_analysis_ids, key=str),
    )
