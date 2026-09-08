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

from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.api.database import Database, build_database
from agent_visibility_analysis.api.dependencies import get_database
from agent_visibility_analysis.api.errors import (
    ApiError,
    handle_api_error,
    handle_http_error,
    handle_unexpected_error,
    handle_validation_error,
)
from agent_visibility_analysis.api.logging import configure_logging
from agent_visibility_analysis.api.models import HealthResponse

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def create_app(
    *,
    settings: ApiSettings | None = None,
    database: Database | None = None,
) -> FastAPI:
    resolved_settings = settings or ApiSettings()
    resolved_database = database or build_database(resolved_settings)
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

    return application


app = create_app()
