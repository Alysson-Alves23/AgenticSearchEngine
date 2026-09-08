from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHttpException
from starlette.middleware.base import RequestResponseEndpoint

from agent_visibility_analysis.api.brand_router import router as brand_router
from agent_visibility_analysis.api.brand_service import (
    DashboardBrandService,
    InvalidComparisonSelectionError,
    SnapshotEntityNotFoundError,
)
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.api.database import Database, build_database
from agent_visibility_analysis.api.dependencies import get_database
from agent_visibility_analysis.api.errors import (
    ApiError,
    handle_api_error,
    handle_evidence_scope_too_large,
    handle_http_error,
    handle_invalid_comparison_selection,
    handle_invalid_cursor,
    handle_read_model_integrity_error,
    handle_snapshot_entity_not_found,
    handle_snapshot_not_found,
    handle_snapshot_run_not_found,
    handle_unexpected_error,
    handle_validation_error,
)
from agent_visibility_analysis.api.evidence_router import router as evidence_router
from agent_visibility_analysis.api.evidence_service import (
    DashboardEvidenceService,
    EvidenceScopeTooLargeError,
)
from agent_visibility_analysis.api.logging import configure_logging
from agent_visibility_analysis.api.models import HealthResponse
from agent_visibility_analysis.api.overview_router import router as overview_router
from agent_visibility_analysis.api.overview_service import (
    DashboardOverviewService,
)
from agent_visibility_analysis.api.pagination import InvalidCursorError
from agent_visibility_analysis.api.read_repository import DashboardReadRepository
from agent_visibility_analysis.api.run_router import router as run_router
from agent_visibility_analysis.api.run_service import (
    DashboardRunService,
    SnapshotRunNotFoundError,
)
from agent_visibility_analysis.api.snapshot_router import router as snapshot_router
from agent_visibility_analysis.api.snapshot_service import (
    DashboardSnapshotService,
    MetricSnapshotNotFoundError,
    ReadModelIntegrityError,
)

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def create_app(
    *,
    settings: ApiSettings | None = None,
    database: Database | None = None,
    snapshot_service: DashboardSnapshotService | None = None,
    run_service: DashboardRunService | None = None,
    overview_service: DashboardOverviewService | None = None,
    brand_service: DashboardBrandService | None = None,
    evidence_service: DashboardEvidenceService | None = None,
) -> FastAPI:
    resolved_settings = settings or ApiSettings()
    resolved_database = database or build_database(resolved_settings)
    read_repository = DashboardReadRepository(resolved_database)
    resolved_snapshot_service = snapshot_service or DashboardSnapshotService(
        read_repository
    )
    resolved_run_service = run_service or DashboardRunService(
        resolved_snapshot_service,
        read_repository,
    )
    resolved_overview_service = overview_service or DashboardOverviewService(
        resolved_snapshot_service
    )
    resolved_brand_service = brand_service or DashboardBrandService(
        resolved_snapshot_service,
        resolved_run_service,
    )
    resolved_evidence_service = evidence_service or DashboardEvidenceService(
        resolved_snapshot_service,
        resolved_run_service,
    )
    logger = configure_logging()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.database.open()
        try:
            yield
        finally:
            application.state.database.close()

    application = FastAPI(
        title="Allead Engine API",
        version="v1",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.database = resolved_database
    application.state.snapshot_service = resolved_snapshot_service
    application.state.run_service = resolved_run_service
    application.state.overview_service = resolved_overview_service
    application.state.brand_service = resolved_brand_service
    application.state.evidence_service = resolved_evidence_service
    application.state.logger = logger

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", REQUEST_ID_HEADER],
    )

    application.add_exception_handler(ApiError, handle_api_error)
    application.add_exception_handler(
        RequestValidationError,
        handle_validation_error,
    )
    application.add_exception_handler(StarletteHttpException, handle_http_error)
    application.add_exception_handler(
        MetricSnapshotNotFoundError,
        handle_snapshot_not_found,
    )
    application.add_exception_handler(
        ReadModelIntegrityError,
        handle_read_model_integrity_error,
    )
    application.add_exception_handler(InvalidCursorError, handle_invalid_cursor)
    application.add_exception_handler(
        SnapshotRunNotFoundError,
        handle_snapshot_run_not_found,
    )
    application.add_exception_handler(
        SnapshotEntityNotFoundError,
        handle_snapshot_entity_not_found,
    )
    application.add_exception_handler(
        InvalidComparisonSelectionError,
        handle_invalid_comparison_selection,
    )
    application.add_exception_handler(
        EvidenceScopeTooLargeError,
        handle_evidence_scope_too_large,
    )
    application.add_exception_handler(Exception, handle_unexpected_error)

    @application.middleware("http")
    async def request_context(
        request: Request,
        call_next: RequestResponseEndpoint,
    ):
        supplied_request_id = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = (
            supplied_request_id
            if REQUEST_ID_PATTERN.fullmatch(supplied_request_id)
            else str(uuid4())
        )
        request.state.request_id = request_id
        started = perf_counter()
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000, 3),
            },
        )
        return response

    @application.get(
        "/api/v1/health/live",
        response_model=HealthResponse,
        tags=["health"],
    )
    def live() -> HealthResponse:
        return HealthResponse()

    @application.get(
        "/api/v1/health/ready",
        response_model=HealthResponse,
        tags=["health"],
    )
    def ready(
        db: Annotated[Database, Depends(get_database)],
    ) -> HealthResponse:
        try:
            db.check()
        except Exception as exc:
            raise ApiError(
                status_code=503,
                code="database_unavailable",
                message="The analysis database is unavailable",
            ) from exc
        return HealthResponse()

    application.include_router(snapshot_router)
    application.include_router(run_router)
    application.include_router(overview_router)
    application.include_router(brand_router)
    application.include_router(evidence_router)

    return application


app = create_app()
