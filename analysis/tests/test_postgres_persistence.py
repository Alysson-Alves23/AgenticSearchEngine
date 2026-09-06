import os

import psycopg
import pytest
from agent_visibility_analysis.normalization.capture_repository import (
    CaptureEvidenceRepository,
)
from agent_visibility_analysis.normalization.repository import (
    NormalizationRepository,
)
from agent_visibility_analysis.normalization.use_case import (
    ProbeNormalizationUseCase,
)


def database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def test_postgres_read_translate_normalize_and_idempotently_persist() -> None:
    dsn = database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
                SELECT r.id, r.record_sha256,
                       r.record #>> '{snapshot,target,provider}',
                       r.record #>> '{snapshot,target,surface}',
                       r.record #>> '{snapshot,target,model}'
                FROM public.probe_runs AS r
                ORDER BY r.created_at, r.id
                LIMIT 1
                """
        )
        row = cursor.fetchone()
    if row is None:
        pytest.skip("Capture database has no probe_runs fixture")

    run_id, record_sha256, provider, surface, requested_model = row
    capture = CaptureEvidenceRepository(connect)
    normalization = NormalizationRepository(connect)
    use_case = ProbeNormalizationUseCase(capture, normalization)

    first = use_case.normalize_run(run_id)
    first_id = normalization.save(first)
    second = use_case.normalize_run(run_id)
    second_id = normalization.save(second)

    versioned = second.model_copy(
        update={
            "provenance": second.provenance.model_copy(
                update={"normalizer_version": "1.1.0"}
            )
        }
    )
    versioned_id = normalization.save(versioned)

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
                SELECT count(*)
                FROM analysis.probe_normalizations
                WHERE run_id = %s
                """,
            (run_id,),
        )
        count_row = cursor.fetchone()
        assert count_row is not None
        count = count_row[0]
        cursor.execute(
            "SELECT record_sha256 FROM public.probe_runs WHERE id = %s",
            (run_id,),
        )
        preserved_record_row = cursor.fetchone()
        assert preserved_record_row is not None
        preserved_record_sha256 = preserved_record_row[0]

    assert first_id == second_id
    assert versioned_id != first_id
    assert count == 2
    assert preserved_record_sha256 == record_sha256
    assert first.target.provider == provider
    assert first.target.surface == surface
    assert first.target.requested_model == requested_model


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE public.probe_runs SET outcome = outcome WHERE false",
        "DELETE FROM public.probe_runs WHERE false",
    ],
)
def test_analysis_runtime_cannot_mutate_capture(statement: str) -> None:
    dsn = database_url()

    with (
        psycopg.connect(dsn) as connection,
        connection.cursor() as cursor,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        cursor.execute(statement)
