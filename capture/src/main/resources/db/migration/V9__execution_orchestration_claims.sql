ALTER TABLE app.executions
  ADD COLUMN orchestration_claim_token uuid,
  ADD COLUMN orchestration_claim_expires_at timestamptz,
  ADD CONSTRAINT execution_claim_pair CHECK (
    (orchestration_claim_token IS NULL) = (orchestration_claim_expires_at IS NULL)
  );
