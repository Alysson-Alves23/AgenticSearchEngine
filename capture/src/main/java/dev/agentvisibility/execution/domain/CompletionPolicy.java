package dev.agentvisibility.execution.domain;

import java.time.Instant;

/**
 * Operational decisions depend on observed transport and provider completion, never on answer
 * meaning.
 */
public final class CompletionPolicy {
  public enum State {
    COMPLETED,
    CANCELLED,
    RETRY_WAIT,
    FAILED
  }

  public record Decision(State state, Instant nextAttempt) {}

  private final RetryPolicy retries = new RetryPolicy();

  public Decision decide(
      TransportResult result,
      boolean providerCompleted,
      boolean cancellationRequested,
      int attemptNumber,
      int maxAttempts) {
    if (result.outcome() == TransportResult.Outcome.RESPONSE && providerCompleted) {
      return new Decision(State.COMPLETED, null);
    }
    if (cancellationRequested) return new Decision(State.CANCELLED, null);
    if (retries.eligible(result, attemptNumber, maxAttempts)) {
      return new Decision(State.RETRY_WAIT, retries.nextAttempt(result, attemptNumber));
    }
    return new Decision(State.FAILED, null);
  }
}
