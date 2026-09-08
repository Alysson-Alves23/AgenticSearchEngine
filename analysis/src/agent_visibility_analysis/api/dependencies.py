from __future__ import annotations

from typing import cast

from fastapi import Request

from agent_visibility_analysis.api.database import Database


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def get_request_id(request: Request) -> str:
    return cast(str, request.state.request_id)
