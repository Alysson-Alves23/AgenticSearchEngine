from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from agent_visibility_analysis.api.dependencies import get_snapshot_query_service
from agent_visibility_analysis.api.models import (
    MetricSnapshotDetailResponse,
    MetricSnapshotHistoryResponse,
    MetricSnapshotListItem,
)
from agent_visibility_analysis.api.snapshot_query_service import (
    SnapshotQueryService,
    ValidatedMetricSnapshot,
)

router = APIRouter(
    prefix="/internal/v1/analysis/metric-snapshots",
    tags=["metric-snapshots"],
)


def _list_item(snapshot: ValidatedMetricSnapshot) -> MetricSnapshotListItem:
    persisted = snapshot.persisted
    document = snapshot.document
    return MetricSnapshotListItem(
        id=persisted.id,
        created_at=persisted.created_at,
        metric_set=document.metric_set,
        schema_version=document.schema_version,
        calculator=document.calculator,
        calculator_version=document.calculator_version,
        scope_sha256=document.scope_sha256,
        document_sha256=persisted.document_sha256,
        coverage=document.coverage,
    )


@router.get("", response_model=MetricSnapshotHistoryResponse)
def list_metric_snapshots(
    service: Annotated[SnapshotQueryService, Depends(get_snapshot_query_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
) -> MetricSnapshotHistoryResponse:
    page = service.list_snapshots(limit=limit, cursor=cursor)
    return MetricSnapshotHistoryResponse(
        items=[_list_item(snapshot) for snapshot in page.items],
        next_cursor=page.next_cursor,
    )


@router.get("/{snapshot_id}", response_model=MetricSnapshotDetailResponse)
def get_metric_snapshot(
    snapshot_id: UUID,
    service: Annotated[SnapshotQueryService, Depends(get_snapshot_query_service)],
) -> MetricSnapshotDetailResponse:
    scope = service.get_scope(snapshot_id)
    item = _list_item(scope.snapshot)
    document = scope.snapshot.document
    return MetricSnapshotDetailResponse(
        **item.model_dump(),
        consolidated_analyses=document.consolidated_analyses,
        entities=document.entities,
    )

