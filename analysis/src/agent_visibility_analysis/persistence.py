from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, TypeAlias

from psycopg import Connection

ConnectionFactory: TypeAlias = Callable[
    [], AbstractContextManager[Connection[Any]]
]

__all__ = ["ConnectionFactory"]
