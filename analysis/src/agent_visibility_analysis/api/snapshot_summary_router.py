from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from agent_visibility_analysis.api.dependencies import get_snapshot_summary_service
from agent_visibility_analysis.api.models import (
    EntityMetricSummary,
    OverviewSnapshotMetadata,
    SnapshotSummaryResponse,
)
from agent_visibility_analysis.api.snapshot_summary_service import (
    SnapshotSummaryQueryService,
)

router = APIRouter(prefix="/api/v1/metric-snapshots", tags=["overview"])


@router.get(
    "/{snapshot_id}/overview",
    response_model=SnapshotSummaryResponse,
)
def get_dashboard_overview(
    snapshot_id: UUID,
    service: Annotated[
        SnapshotSummaryQueryService,
        Depends(get_snapshot_summary_service),
    ],
) -> SnapshotSummaryResponse:
    overview = service.get_overview(snapshot_id)
    persisted = overview.snapshot.persisted
    document = overview.snapshot.document
    return SnapshotSummaryResponse(
        snapshot=OverviewSnapshotMetadata(
            id=persisted.id,
            created_at=persisted.created_at,
            metric_set=document.metric_set,
            schema_version=document.schema_version,
            calculator=document.calculator,
            calculator_version=document.calculator_version,
            scope_sha256=document.scope_sha256,
            document_sha256=persisted.document_sha256,
        ),
        coverage=overview.coverage,
        entities=[
            EntityMetricSummary(
                canonical_name=item.canonical_name,
                **item.metrics.model_dump(),
            )
            for item in overview.entities
        ],
    )


__all__ = ["router"]


