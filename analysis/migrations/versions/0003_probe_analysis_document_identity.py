"""Include the exact document in semantic analysis idempotency."""

from alembic import op


revision = "0003_analysis_doc_key"
down_revision = "0002_probe_analyses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
        DROP CONSTRAINT IF EXISTS probe_analyses_execution_key_unique
        """
    )
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
        DROP CONSTRAINT IF EXISTS probe_analyses_execution_key_key
        """
    )
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
        ADD CONSTRAINT probe_analyses_execution_document_unique
        UNIQUE (execution_key, document_sha256)
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1
            FROM analysis.probe_analyses
            GROUP BY execution_key
            HAVING COUNT(*) > 1
          ) THEN
            RAISE EXCEPTION
              'Cannot downgrade probe analyses: duplicate execution_key values exist';
          END IF;
        END
        $$
        """
    )
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
        DROP CONSTRAINT IF EXISTS probe_analyses_execution_document_unique
        """
    )
    op.execute(
        """
        ALTER TABLE analysis.probe_analyses
        ADD CONSTRAINT probe_analyses_execution_key_unique
        UNIQUE (execution_key)
        """
    )
