from __future__ import annotations

from typing import cast

from fastapi import Request

from agent_visibility_analysis.api.brand_service import DashboardBrandService
from agent_visibility_analysis.api.database import Database
from agent_visibility_analysis.api.evidence_service import (
    DashboardEvidenceService,
)
from agent_visibility_analysis.api.overview_service import (
    DashboardOverviewService,
)
from agent_visibility_analysis.api.run_service import DashboardRunService
from agent_visibility_analysis.api.snapshot_service import (
    DashboardSnapshotService,
)


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def get_request_id(request: Request) -> str:
    return cast(str, request.state.request_id)


def get_snapshot_service(request: Request) -> DashboardSnapshotService:
    return cast(DashboardSnapshotService, request.app.state.snapshot_service)


def get_run_service(request: Request) -> DashboardRunService:
    return cast(DashboardRunService, request.app.state.run_service)


def get_overview_service(request: Request) -> DashboardOverviewService:
    return cast(
        DashboardOverviewService,
        request.app.state.overview_service,
    )


def get_brand_service(request: Request) -> DashboardBrandService:
    return cast(DashboardBrandService, request.app.state.brand_service)


def get_evidence_service(request: Request) -> DashboardEvidenceService:
    return cast(
        DashboardEvidenceService,
        request.app.state.evidence_service,
    )
