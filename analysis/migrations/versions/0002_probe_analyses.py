"""Create the generic semantic analysis store."""

from alembic import op


revision = "0002_probe_analyses"
down_revision = "0001_probe_normalizations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analysis.probe_analyses (
          id uuid PRIMARY KEY,
          run_id uuid NOT NULL,
          normalization_id uuid,
          analysis_type text NOT NULL,
          schema_version text NOT NULL,
          normalization_status text NOT NULL CHECK (
            normalization_status IN (
              'NORMALIZED', 'NO_RESPONSE', 'PARSE_ERROR', 'UNSUPPORTED'
            )
          ),
          analyzer text NOT NULL,
          analyzer_version text NOT NULL,
          judge text,
          judge_version text,
          provider text,
          requested_model text,
          reported_model text,
          prompt_version text,
          execution_key text NOT NULL,
          document jsonb NOT NULL,
          document_sha256 text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          CONSTRAINT probe_analyses_execution_key_unique
            UNIQUE (execution_key)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX probe_analyses_run
        ON analysis.probe_analyses (run_id, analysis_type, created_at, id)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS analysis.probe_analyses")
