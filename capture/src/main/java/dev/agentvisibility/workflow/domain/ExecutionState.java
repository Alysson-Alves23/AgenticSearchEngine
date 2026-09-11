package dev.agentvisibility.workflow.domain;

public enum ExecutionState {
  CREATED,
  QUEUED,
  CAPTURING,
  ANALYZING,
  FINALIZING,
  COMPLETED,
  PARTIAL_FAILED,
  FAILED,
  CANCELLED
}
