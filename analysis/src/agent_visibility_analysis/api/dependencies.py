from __future__ import annotations

from typing import cast

from fastapi import Request

from agent_visibility_analysis.api.database import Database
from agent_visibility_analysis.api.entity_service import EntityQueryService
from agent_visibility_analysis.api.evidence_query_service import (
    EvidenceQueryService,
)
from agent_visibility_analysis.api.run_query_service import RunQueryService
from agent_visibility_analysis.api.snapshot_query_service import (
    SnapshotQueryService,
)
from agent_visibility_analysis.api.snapshot_summary_service import (
    SnapshotSummaryQueryService,
)


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def get_request_id(request: Request) -> str:
    return cast(str, request.state.request_id)


def get_snapshot_query_service(request: Request) -> SnapshotQueryService:
    return cast(SnapshotQueryService, request.app.state.snapshot_query_service)


def get_run_query_service(request: Request) -> RunQueryService:
    return cast(RunQueryService, request.app.state.run_query_service)


def get_snapshot_summary_service(request: Request) -> SnapshotSummaryQueryService:
    return cast(
        SnapshotSummaryQueryService,
        request.app.state.snapshot_summary_service,
    )


def get_entity_service(request: Request) -> EntityQueryService:
    return cast(EntityQueryService, request.app.state.entity_service)


def get_evidence_query_service(request: Request) -> EvidenceQueryService:
    return cast(
        EvidenceQueryService,
        request.app.state.evidence_query_service,
    )


