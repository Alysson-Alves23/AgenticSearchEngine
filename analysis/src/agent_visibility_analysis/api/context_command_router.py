from __future__ import annotations

from typing import Annotated, Protocol, cast

from fastapi import APIRouter, Depends, Request, status

from agent_visibility_analysis.api.context_command_models import (
    AnalysisContextResponse,
    CreateAnalysisContextRequest,
)
from agent_visibility_analysis.api.errors import ApiError
from agent_visibility_analysis.api.internal_auth import require_internal_token
from agent_visibility_analysis.jobs.runtime import AnalysisRuntimeConfigurationError
from agent_visibility_analysis.probe_analysis.context_repository import (
    PersistedAnalysisContext,
)
from agent_visibility_analysis.probe_analysis.model import AnalysisContext


class AnalysisContextCommands(Protocol):
    def save(self, context: AnalysisContext) -> PersistedAnalysisContext: ...


class UnavailableAnalysisContextCommands:
    def __init__(self, reason: str) -> None:
        self._reason = reason

    def save(self, context: AnalysisContext) -> PersistedAnalysisContext:
        del context
        raise AnalysisRuntimeConfigurationError(self._reason)


def get_analysis_context_commands(request: Request) -> AnalysisContextCommands:
    return cast(
        AnalysisContextCommands,
        request.app.state.analysis_context_commands,
    )


router = APIRouter(
    prefix="/internal/v1/analysis/contexts",
    tags=["analysis-commands"],
    dependencies=[Depends(require_internal_token)],
)


@router.post(
    "",
    response_model=AnalysisContextResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_context(
    command: CreateAnalysisContextRequest,
    service: Annotated[
        AnalysisContextCommands,
        Depends(get_analysis_context_commands),
    ],
) -> AnalysisContextResponse:
    try:
        persisted = service.save(command.as_context())
    except AnalysisRuntimeConfigurationError as error:
        raise ApiError(
            status_code=503,
            code="analysis_runtime_unavailable",
            message="The analysis context runtime is unavailable",
        ) from error
    return AnalysisContextResponse.from_persisted(persisted)


__all__ = [
    "AnalysisContextCommands",
    "UnavailableAnalysisContextCommands",
    "router",
]
