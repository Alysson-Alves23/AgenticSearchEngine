from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

database_url = os.environ.get("ANALYSIS_DATABASE_URL") or os.environ.get(
    "DATABASE_URL"
)
if not database_url:
    raise RuntimeError(
        "Set ANALYSIS_DATABASE_URL or DATABASE_URL before running Alembic"
    )

# The project installs psycopg 3, while SQLAlchemy's bare PostgreSQL URL still
# selects the legacy psycopg2 driver. Keep ordinary deployment URLs usable and
# make the installed driver explicit at the Alembic boundary.
if database_url.startswith("postgresql://"):
    database_url = database_url.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1,
    )
elif database_url.startswith("postgres://"):
    database_url = database_url.replace(
        "postgres://",
        "postgresql+psycopg://",
        1,
    )
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

target_metadata = None


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=True,
        version_table_schema="analysis",
    )

    with context.begin_transaction():
        context.execute("CREATE SCHEMA IF NOT EXISTS analysis")
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
            version_table_schema="analysis",
        )

        with context.begin_transaction():
            connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS analysis")
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
