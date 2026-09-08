from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHttpException

from agent_visibility_analysis.api.pagination import InvalidCursorError


@dataclass(frozen=True)
class ApiError(Exception):
    status_code: int
    code: str
    message: str


def error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
            }
        },
        headers={"X-Request-ID": request_id},
    )


def request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unavailable")


async def handle_api_error(request: Request, exc: Exception) -> JSONResponse:
    api_error = cast(ApiError, exc)
    return error_response(
        status_code=api_error.status_code,
        code=api_error.code,
        message=api_error.message,
        request_id=request_id(request),
    )


async def handle_validation_error(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    validation_error = cast(RequestValidationError, exc)
    del validation_error
    return error_response(
        status_code=422,
        code="request_validation_error",
        message="The request is invalid",
        request_id=request_id(request),
    )


async def handle_http_error(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    http_error = cast(StarletteHttpException, exc)
    if http_error.status_code == 404:
        code = "route_not_found"
        message = "The requested route was not found"
    else:
        code = "http_error"
        message = "The request could not be completed"
    return error_response(
        status_code=http_error.status_code,
        code=code,
        message=message,
        request_id=request_id(request),
    )


async def handle_unexpected_error(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del exc
    request.app.state.logger.error(
        "request_failed",
        extra={"request_id": request_id(request)},
    )
    return error_response(
        status_code=500,
        code="internal_error",
        message="An internal error occurred",
        request_id=request_id(request),
    )


async def handle_snapshot_not_found(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del exc
    return error_response(
        status_code=404,
        code="metric_snapshot_not_found",
        message="Metric snapshot was not found",
        request_id=request_id(request),
    )


async def handle_read_model_integrity_error(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del exc
    return error_response(
        status_code=500,
        code="read_model_integrity_error",
        message="Persisted analytics failed integrity validation",
        request_id=request_id(request),
    )


async def handle_invalid_cursor(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    invalid_cursor = cast(InvalidCursorError, exc)
    return error_response(
        status_code=400,
        code="invalid_cursor",
        message=str(invalid_cursor),
        request_id=request_id(request),
    )


async def handle_snapshot_run_not_found(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del exc
    return error_response(
        status_code=404,
        code="snapshot_run_not_found",
        message="Run was not found in the metric snapshot",
        request_id=request_id(request),
    )


async def handle_snapshot_entity_not_found(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del exc
    return error_response(
        status_code=404,
        code="snapshot_entity_not_found",
        message="Entity was not found in the metric snapshot",
        request_id=request_id(request),
    )


async def handle_invalid_comparison_selection(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    return error_response(
        status_code=400,
        code="invalid_comparison_selection",
        message=str(exc),
        request_id=request_id(request),
    )


async def handle_evidence_scope_too_large(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del exc
    return error_response(
        status_code=413,
        code="evidence_scope_too_large",
        message="Evidence scope exceeds the bounded v1 projection limits",
        request_id=request_id(request),
    )


__all__ = [
    "ApiError",
    "handle_api_error",
    "handle_evidence_scope_too_large",
    "handle_http_error",
    "handle_invalid_comparison_selection",
    "handle_invalid_cursor",
    "handle_read_model_integrity_error",
    "handle_snapshot_entity_not_found",
    "handle_snapshot_not_found",
    "handle_snapshot_run_not_found",
    "handle_unexpected_error",
    "handle_validation_error",
]
