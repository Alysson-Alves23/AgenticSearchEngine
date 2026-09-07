"""Create the append-only aggregate metric snapshot store."""

from alembic import op


revision = "0004_metric_snapshots"
down_revision = "0003_analysis_doc_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analysis.metric_snapshots (
          id uuid PRIMARY KEY,
          metric_set text NOT NULL,
          schema_version text NOT NULL,
          calculator text NOT NULL,
          calculator_version text NOT NULL,
          scope_sha256 text NOT NULL,
          document jsonb NOT NULL,
          document_sha256 text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          CONSTRAINT metric_snapshots_scope_document_unique
            UNIQUE (scope_sha256, document_sha256)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX metric_snapshots_scope
        ON analysis.metric_snapshots (scope_sha256, created_at, id)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS analysis.metric_snapshots")
