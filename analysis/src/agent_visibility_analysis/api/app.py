from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHttpException
from starlette.middleware.base import RequestResponseEndpoint

from agent_visibility_analysis.api.command_router import (
    AnalysisBatchCommands,
    UnavailableAnalysisBatchCommands,
)
from agent_visibility_analysis.api.command_router import (
    router as command_router,
)
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.api.context_command_router import (
    AnalysisContextCommands,
    UnavailableAnalysisContextCommands,
)
from agent_visibility_analysis.api.context_command_router import (
    router as context_command_router,
)
from agent_visibility_analysis.api.database import Database, build_database
from agent_visibility_analysis.api.dependencies import get_database
from agent_visibility_analysis.api.entity_router import router as entity_router
from agent_visibility_analysis.api.entity_service import (
    EntityQueryService,
    SnapshotEntityNotFoundError,
)
from agent_visibility_analysis.api.errors import (
    ApiError,
    handle_api_error,
    handle_evidence_scope_too_large,
    handle_http_error,
    handle_invalid_cursor,
    handle_read_model_integrity_error,
    handle_snapshot_entity_not_found,
    handle_snapshot_not_found,
    handle_snapshot_run_not_found,
    handle_unexpected_error,
    handle_validation_error,
)
from agent_visibility_analysis.api.evidence_query_service import (
    EvidenceQueryService,
    EvidenceScopeTooLargeError,
)
from agent_visibility_analysis.api.evidence_router import router as evidence_router
from agent_visibility_analysis.api.internal_auth import require_internal_token
from agent_visibility_analysis.api.logging import configure_logging
from agent_visibility_analysis.api.metric_command_router import MetricCommands
from agent_visibility_analysis.api.metric_command_router import (
    router as metric_command_router,
)
from agent_visibility_analysis.api.models import HealthResponse
from agent_visibility_analysis.api.pagination import InvalidCursorError
from agent_visibility_analysis.api.read_repository import AnalysisReadRepository
from agent_visibility_analysis.api.run_query_service import (
    RunQueryService,
    SnapshotRunNotFoundError,
)
from agent_visibility_analysis.api.run_router import router as run_router
from agent_visibility_analysis.api.snapshot_query_service import (
    MetricSnapshotNotFoundError,
    ReadModelIntegrityError,
    SnapshotQueryService,
)
from agent_visibility_analysis.api.snapshot_router import router as snapshot_router
from agent_visibility_analysis.api.source_router import router as source_router
from agent_visibility_analysis.api.source_service import SourceQueryService
from agent_visibility_analysis.jobs.runtime import (
    AnalysisRuntime,
    AnalysisRuntimeConfigurationError,
    build_analysis_runtime,
)
from agent_visibility_analysis.metrics.commands import MetricSnapshotCommands
from agent_visibility_analysis.metrics.repository import MetricSnapshotRepository
from agent_visibility_analysis.metrics.service import MetricsService
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)
from agent_visibility_analysis.probe_analysis.repository import ProbeAnalysisRepository

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def create_app(
    *,
    settings: ApiSettings | None = None,
    database: Database | None = None,
    snapshot_query_service: SnapshotQueryService | None = None,
    run_query_service: RunQueryService | None = None,
    entity_service: EntityQueryService | None = None,
    evidence_query_service: EvidenceQueryService | None = None,
    analysis_batch_commands: AnalysisBatchCommands | None = None,
    analysis_context_commands: AnalysisContextCommands | None = None,
    metric_snapshot_commands: MetricCommands | None = None,
) -> FastAPI:
    resolved_settings = settings or ApiSettings()
    resolved_database = database or build_database(resolved_settings)
    read_repository = AnalysisReadRepository(resolved_database)
    resolved_snapshot_query_service = snapshot_query_service or SnapshotQueryService(
        read_repository
    )
    resolved_run_query_service = run_query_service or RunQueryService(
        resolved_snapshot_query_service,
        read_repository,
    )
    resolved_entity_service = entity_service or EntityQueryService(
        resolved_snapshot_query_service,
        resolved_run_query_service,
    )
    resolved_evidence_query_service = evidence_query_service or EvidenceQueryService(
        resolved_snapshot_query_service,
        resolved_run_query_service,
    )
    analysis_runtime: AnalysisRuntime | None = None
    resolved_analysis_batch_commands: AnalysisBatchCommands
    if analysis_batch_commands is None:
        try:
            analysis_runtime = build_analysis_runtime(
                resolved_settings,
                resolved_database,
            )
            resolved_analysis_batch_commands = analysis_runtime.batch_service
        except AnalysisRuntimeConfigurationError as error:
            resolved_analysis_batch_commands = UnavailableAnalysisBatchCommands(
                str(error)
            )
    else:
        resolved_analysis_batch_commands = analysis_batch_commands
    resolved_analysis_context_commands: AnalysisContextCommands
    if analysis_context_commands is not None:
        resolved_analysis_context_commands = analysis_context_commands
    elif resolved_settings.database_url_value() is not None:
        resolved_analysis_context_commands = AnalysisContextRepository(
            resolved_database.connection
        )
    else:
        resolved_analysis_context_commands = UnavailableAnalysisContextCommands(
            "ANALYSIS_DATABASE_URL is not configured"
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
    application.state.snapshot_query_service = resolved_snapshot_query_service
    application.state.run_query_service = resolved_run_query_service
    application.state.entity_service = resolved_entity_service
    application.state.evidence_query_service = resolved_evidence_query_service
    application.state.analysis_runtime = analysis_runtime
    application.state.analysis_batch_commands = resolved_analysis_batch_commands
    application.state.analysis_context_commands = (
        resolved_analysis_context_commands
    )
    application.state.metric_snapshot_commands = metric_snapshot_commands
    if metric_snapshot_commands is None and resolved_settings.database_url_value() is not None:
        application.state.metric_snapshot_commands = MetricSnapshotCommands(
            MetricsService(ProbeAnalysisRepository(resolved_database.connection)),
            MetricSnapshotRepository(resolved_database.connection),
        )
    application.state.source_query_service = SourceQueryService(resolved_snapshot_query_service, AnalysisContextRepository(lambda: resolved_database.connection()))
    application.state.logger = logger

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
        "/internal/v1/analysis/health/live",
        response_model=HealthResponse,
        tags=["health"],
    )
    def live() -> HealthResponse:
        return HealthResponse()

    @application.get(
        "/internal/v1/analysis/health/ready",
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

    internal_auth = [Depends(require_internal_token)]
    application.include_router(snapshot_router, dependencies=internal_auth)
    application.include_router(source_router, dependencies=internal_auth)
    application.include_router(run_router, dependencies=internal_auth)
    application.include_router(entity_router, dependencies=internal_auth)
    application.include_router(evidence_router, dependencies=internal_auth)
    application.include_router(command_router)
    application.include_router(context_command_router)
    application.include_router(metric_command_router)

    return application


app = create_app()
