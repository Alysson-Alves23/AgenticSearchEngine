from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from time import monotonic, sleep

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

ROLE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DeploymentConfigurationError(ValueError):
    """Required deployment configuration is missing or unsafe."""


def migrate_and_apply_permissions() -> None:
    migration_url = _required_environment("ANALYSIS_MIGRATION_DATABASE_URL")
    runtime_user = os.environ.get("ANALYSIS_RUNTIME_USER", "analysis_runtime")
    runtime_password = _required_environment("ANALYSIS_RUNTIME_PASSWORD")
    if ROLE_PATTERN.fullmatch(runtime_user) is None:
        raise DeploymentConfigurationError(
            "ANALYSIS_RUNTIME_USER must be a simple PostgreSQL identifier"
        )

    with psycopg.connect(migration_url, autocommit=True) as connection:
        _ensure_runtime_role(connection, runtime_user, runtime_password)

    os.environ["ANALYSIS_DATABASE_URL"] = migration_url
    root = _deployment_root()
    alembic_config = Config(str(root / "alembic.ini"))
    command.upgrade(alembic_config, "head")

    permissions_path = root / "sql" / "permissions.sql"
    with psycopg.connect(migration_url, autocommit=True) as connection:
        _wait_for_capture_schema(connection)
        _apply_permissions(connection, permissions_path, runtime_user)


def _required_environment(name: str) -> str:
    value = os.environ.get(name)
    if value is None or not value.strip():
        raise DeploymentConfigurationError(f"{name} is required")
    return value


def _deployment_root() -> Path:
    configured = os.environ.get("ANALYSIS_DEPLOYMENT_ROOT")
    candidates = [
        Path(configured) if configured else None,
        Path.cwd(),
        Path.cwd() / "analysis",
        Path(__file__).resolve().parents[2],
    ]
    for candidate in candidates:
        if (
            candidate is not None
            and (candidate / "alembic.ini").is_file()
            and (candidate / "sql" / "permissions.sql").is_file()
        ):
            return candidate
    raise DeploymentConfigurationError(
        "Could not locate alembic.ini and sql/permissions.sql"
    )


def _ensure_runtime_role(
    connection: psycopg.Connection,
    runtime_user: str,
    runtime_password: str,
) -> None:
    exists = connection.execute(
        "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)",
        (runtime_user,),
    ).fetchone()
    if exists != (True,):
        connection.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(runtime_user),
                sql.Literal(runtime_password),
            )
        )
    else:
        connection.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(runtime_user),
                sql.Literal(runtime_password),
            )
        )


def _wait_for_capture_schema(connection: psycopg.Connection) -> None:
    configured = os.environ.get("ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS", "60")
    try:
        timeout_seconds = float(configured)
    except ValueError as exc:
        raise DeploymentConfigurationError(
            "ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS must be numeric"
        ) from exc
    if not 0 <= timeout_seconds <= 300:
        raise DeploymentConfigurationError(
            "ANALYSIS_CAPTURE_SCHEMA_WAIT_SECONDS must be between 0 and 300"
        )
    deadline = monotonic() + timeout_seconds
    while True:
        row = connection.execute(
            """
            SELECT
              to_regclass('public.probe_runs'),
              to_regclass('public.probe_artifacts'),
              to_regclass('public.probe_jobs')
            """
        ).fetchone()
        if row is not None and all(value is not None for value in row):
            return
        if monotonic() >= deadline:
            raise RuntimeError(
                "Capture schema was not available before the deployment timeout"
            )
        sleep(min(1.0, max(0.0, deadline - monotonic())))


def _apply_permissions(
    connection: psycopg.Connection,
    permissions_path: Path,
    runtime_user: str,
) -> None:
    quoted_role = sql.Identifier(runtime_user).as_string(connection)
    source = permissions_path.read_text(encoding="utf-8")
    rendered = source.replace("analysis_runtime", quoted_role)
    for statement in rendered.split(";"):
        if statement.strip():
            connection.execute(statement)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Allead Engine Analysis deployment operations"
    )
    parser.add_argument("operation", choices=["migrate"])
    arguments = parser.parse_args()
    if arguments.operation == "migrate":
        migrate_and_apply_permissions()


if __name__ == "__main__":  # pragma: no cover - container entry point
    main()


__all__ = [
    "DeploymentConfigurationError",
    "migrate_and_apply_permissions",
]
