"""Create durable operational jobs for the complete analysis pipeline."""

from alembic import op

revision = "0006_analysis_jobs"
down_revision = "0005_analysis_contexts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analysis.analysis_batches (
          id uuid PRIMARY KEY,
          idempotency_key text NOT NULL,
          request_sha256 text NOT NULL CHECK (
            request_sha256 ~ '^[0-9a-f]{64}$'
          ),
          context_id uuid NOT NULL,
          context_sha256 text NOT NULL CHECK (
            context_sha256 ~ '^[0-9a-f]{64}$'
          ),
          analysis_profile jsonb NOT NULL CHECK (
            jsonb_typeof(analysis_profile) = 'object'
          ),
          resolved_profile_sha256 text NOT NULL CHECK (
            resolved_profile_sha256 ~ '^[0-9a-f]{64}$'
          ),
          state text NOT NULL CHECK (
            state IN (
              'PENDING', 'RUNNING', 'SUCCEEDED',
              'RETRYABLE_FAILED', 'FAILED'
            )
          ),
          total_items integer NOT NULL CHECK (total_items > 0),
          succeeded_items integer NOT NULL DEFAULT 0 CHECK (succeeded_items >= 0),
          failed_items integer NOT NULL DEFAULT 0 CHECK (failed_items >= 0),
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          started_at timestamptz,
          finished_at timestamptz,
          CONSTRAINT analysis_batches_idempotency_unique
            UNIQUE (idempotency_key),
          CONSTRAINT analysis_batches_context_reference
            FOREIGN KEY (context_id, context_sha256)
            REFERENCES analysis.analysis_contexts(id, document_sha256),
          CONSTRAINT analysis_batches_counts_valid CHECK (
            succeeded_items + failed_items <= total_items
          )
        )
        """
    )
    op.execute(
        """
        CREATE TABLE analysis.analysis_batch_items (
          id uuid PRIMARY KEY,
          batch_id uuid NOT NULL REFERENCES analysis.analysis_batches(id),
          run_id uuid NOT NULL,
          state text NOT NULL CHECK (
            state IN (
              'PENDING', 'RUNNING', 'SUCCEEDED',
              'RETRYABLE_FAILED', 'FAILED'
            )
          ),
          attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
          max_attempts integer NOT NULL CHECK (max_attempts BETWEEN 1 AND 20),
          available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          lease_token uuid,
          lease_owner text,
          lease_expires_at timestamptz,
          heartbeat_at timestamptz,
          last_error_code text,
          last_error_summary text,
          consolidated_analysis_id uuid REFERENCES analysis.probe_analyses(id),
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          started_at timestamptz,
          finished_at timestamptz,
          updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          CONSTRAINT analysis_batch_items_run_unique UNIQUE (batch_id, run_id),
          CONSTRAINT analysis_batch_items_lease_consistency CHECK (
            (state = 'RUNNING'
              AND lease_token IS NOT NULL
              AND lease_owner IS NOT NULL
              AND lease_expires_at IS NOT NULL)
            OR
            (state <> 'RUNNING'
              AND lease_token IS NULL
              AND lease_owner IS NULL
              AND lease_expires_at IS NULL)
          ),
          CONSTRAINT analysis_batch_items_result_consistency CHECK (
            (state = 'SUCCEEDED' AND consolidated_analysis_id IS NOT NULL)
            OR
            (state <> 'SUCCEEDED' AND consolidated_analysis_id IS NULL)
          )
        )
        """
    )
    op.execute(
        """
        CREATE INDEX analysis_batch_items_claim
        ON analysis.analysis_batch_items (available_at, created_at, id)
        WHERE state IN ('PENDING', 'RETRYABLE_FAILED')
        """
    )
    op.execute(
        """
        CREATE INDEX analysis_batch_items_expired_lease
        ON analysis.analysis_batch_items (lease_expires_at, id)
        WHERE state = 'RUNNING'
        """
    )
    op.execute(
        """
        CREATE INDEX analysis_batches_state
        ON analysis.analysis_batches (state, created_at, id)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS analysis.analysis_batch_items")
    op.execute("DROP TABLE IF EXISTS analysis.analysis_batches")
