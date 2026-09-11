"""Persist versioned semantic analysis contexts and bind analyses to them."""

from alembic import op

revision = "0005_analysis_contexts"
down_revision = "0004_metric_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analysis.analysis_contexts (
          id uuid PRIMARY KEY,
          schema_version text NOT NULL,
          document jsonb NOT NULL CHECK (jsonb_typeof(document) = 'object'),
          document_sha256 text NOT NULL CHECK (
            document_sha256 ~ '^[0-9a-f]{64}$'
          ),
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          CONSTRAINT analysis_contexts_document_unique UNIQUE (document_sha256),
          CONSTRAINT analysis_contexts_id_document_unique
            UNIQUE (id, document_sha256)
        )
        """
    )
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
          ADD COLUMN context_id uuid,
          ADD COLUMN context_sha256 text,
          ADD CONSTRAINT probe_analyses_context_pair CHECK (
            (context_id IS NULL AND context_sha256 IS NULL)
            OR (context_id IS NOT NULL AND context_sha256 IS NOT NULL)
          ),
          ADD CONSTRAINT probe_analyses_context_reference
            FOREIGN KEY (context_id, context_sha256)
            REFERENCES analysis.analysis_contexts(id, document_sha256)
        """
    )
    op.execute(
        """
        CREATE INDEX probe_analyses_context
        ON analysis.probe_analyses (context_id, analysis_type, created_at, id)
        WHERE context_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS analysis.probe_analyses_context")
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
          DROP CONSTRAINT IF EXISTS probe_analyses_context_reference,
          DROP CONSTRAINT IF EXISTS probe_analyses_context_pair,
          DROP COLUMN IF EXISTS context_sha256,
          DROP COLUMN IF EXISTS context_id
        """
    )
    op.execute("DROP TABLE IF EXISTS analysis.analysis_contexts")
