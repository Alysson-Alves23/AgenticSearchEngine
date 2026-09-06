"""Create the analysis normalization store."""

from alembic import op


revision = "0001_probe_normalizations"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS analysis")
    op.execute(
        """
        CREATE TABLE analysis.probe_normalizations (
          id uuid PRIMARY KEY,
          run_id uuid NOT NULL,
          status text NOT NULL CHECK (
            status IN ('NORMALIZED', 'NO_RESPONSE', 'PARSE_ERROR', 'UNSUPPORTED')
          ),
          schema_version text NOT NULL,
          normalizer text NOT NULL,
          normalizer_version text NOT NULL,
          input_artifact_id uuid,
          input_sha256 text,
          normalized_document jsonb NOT NULL,
          normalized_sha256 text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          UNIQUE (run_id, normalizer, normalizer_version)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX probe_normalizations_run
        ON analysis.probe_normalizations (run_id, created_at, id)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS analysis.probe_normalizations")
