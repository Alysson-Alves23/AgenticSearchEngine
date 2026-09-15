from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from agent_visibility_analysis.api.source_service import (
    SourceQueryService,
    SourcesResponse,
)

router = APIRouter(prefix="/internal/v1/analysis/metric-snapshots", tags=["sources"])


def get_service(request: Request) -> SourceQueryService:
    return cast(SourceQueryService, request.app.state.source_query_service)


@router.get("/{snapshot_id}/sources", response_model=SourcesResponse)
def sources(snapshot_id: UUID, service: Annotated[SourceQueryService, Depends(get_service)]) -> SourcesResponse:
    return service.sources(snapshot_id)
