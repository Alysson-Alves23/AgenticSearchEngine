from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Header, Request

from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.api.errors import ApiError


def require_internal_token(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    settings: ApiSettings = request.app.state.settings
    expected = settings.internal_token_value()
    if expected is None:
        raise ApiError(
            status_code=503,
            code="internal_auth_unconfigured",
            message="Internal service authentication is not configured",
        )

    scheme, separator, supplied = (authorization or "").partition(" ")
    valid_scheme = separator == " " and scheme.lower() == "bearer"
    valid_token = secrets.compare_digest(supplied, expected)
    if not valid_scheme or not valid_token:
        raise ApiError(
            status_code=401,
            code="invalid_internal_token",
            message="Internal service authentication failed",
            headers={"WWW-Authenticate": "Bearer"},
        )


__all__ = ["require_internal_token"]
