from __future__ import annotations

import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb


def database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_analysis_runtime_can_select_and_insert_analytic_data() -> None:
    connection = psycopg.connect(database_url())
    snapshot_id = uuid4()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM analysis.metric_snapshots")
            assert cursor.fetchone() is not None
            cursor.execute(
                """
                INSERT INTO analysis.metric_snapshots (
                  id, metric_set, schema_version, calculator,
                  calculator_version, scope_sha256, document, document_sha256
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    snapshot_id,
                    "permission-test",
                    "1.0",
                    "permission-test",
                    "1.0.0",
                    "a" * 64,
                    Jsonb({"permission_test": True}),
                    "b" * 64,
                ),
            )
            assert cursor.fetchone() == (snapshot_id,)
    finally:
        connection.rollback()
        connection.close()


@pytest.mark.parametrize(
    "table_name",
    [
        "analysis.probe_normalizations",
        "analysis.probe_analyses",
        "analysis.metric_snapshots",
        "analysis.analysis_contexts",
    ],
)
def test_analysis_runtime_has_append_only_privilege_matrix(
    table_name: str,
) -> None:
    with psycopg.connect(database_url()) as connection:
        privileges = connection.execute(
            """
            SELECT
              has_table_privilege(current_user, %s, 'SELECT'),
              has_table_privilege(current_user, %s, 'INSERT'),
              has_table_privilege(current_user, %s, 'UPDATE'),
              has_table_privilege(current_user, %s, 'DELETE'),
              has_table_privilege(current_user, %s, 'TRUNCATE'),
              has_table_privilege(current_user, %s, 'REFERENCES'),
              has_table_privilege(current_user, %s, 'TRIGGER')
            """,
            (table_name,) * 7,
        ).fetchone()

    assert privileges == (True, True, False, False, False, False, False)


@pytest.mark.parametrize(
    "table_name",
    [
        "analysis.analysis_batches",
        "analysis.analysis_batch_items",
    ],
)
def test_analysis_runtime_has_table_level_job_privileges(
    table_name: str,
) -> None:
    with psycopg.connect(database_url()) as connection:
        privileges = connection.execute(
            """
            SELECT
              has_table_privilege(current_user, %s, 'SELECT'),
              has_table_privilege(current_user, %s, 'INSERT'),
              has_table_privilege(current_user, %s, 'UPDATE'),
              has_table_privilege(current_user, %s, 'DELETE'),
              has_table_privilege(current_user, %s, 'TRUNCATE'),
              has_table_privilege(current_user, %s, 'REFERENCES'),
              has_table_privilege(current_user, %s, 'TRIGGER')
            """,
            (table_name,) * 7,
        ).fetchone()

    assert privileges == (True, True, False, False, False, False, False)


@pytest.mark.parametrize(
    ("table_name", "mutable_column", "immutable_column"),
    [
        ("analysis.analysis_batches", "state", "context_id"),
        ("analysis.analysis_batch_items", "state", "run_id"),
    ],
)
def test_analysis_runtime_updates_only_mutable_job_columns(
    table_name: str,
    mutable_column: str,
    immutable_column: str,
) -> None:
    with psycopg.connect(database_url()) as connection:
        privileges = connection.execute(
            """
            SELECT
              has_column_privilege(current_user, %s, %s, 'UPDATE'),
              has_column_privilege(current_user, %s, %s, 'UPDATE')
            """,
            (
                table_name,
                mutable_column,
                table_name,
                immutable_column,
            ),
        ).fetchone()

    assert privileges == (True, False)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE analysis.metric_snapshots SET metric_set = metric_set WHERE false",
        "DELETE FROM analysis.metric_snapshots WHERE false",
        "TRUNCATE TABLE analysis.metric_snapshots",
        "ALTER TABLE analysis.metric_snapshots ADD COLUMN forbidden_test text",
        "DROP TABLE analysis.metric_snapshots",
    ],
)
def test_analysis_runtime_cannot_mutate_or_own_schema(statement: str) -> None:
    connection = psycopg.connect(database_url())
    try:
        with (
            connection.cursor() as cursor,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            cursor.execute(statement)
    finally:
        connection.rollback()
        connection.close()
