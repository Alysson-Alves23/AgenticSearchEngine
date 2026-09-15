package dev.agentvisibility.workflow.application;

import java.time.Duration;

public record ExecutionOrchestrationPolicy(
    int analysisMaxAttempts, Duration initialRetryDelay, Duration maxRetryDelay,
    int maxAttempts, Duration leaseDuration) {
  public ExecutionOrchestrationPolicy {
    if (maxAttempts < 1 || leaseDuration == null || leaseDuration.isNegative() || leaseDuration.isZero()
        || analysisMaxAttempts < 1
        || initialRetryDelay == null
        || initialRetryDelay.isNegative()
        || initialRetryDelay.isZero()
        || maxRetryDelay == null
        || maxRetryDelay.compareTo(initialRetryDelay) < 0) {
      throw new IllegalArgumentException("Invalid execution orchestration policy");
    }
  }

  public Duration retryDelay(int previousAttempts) {
    int exponent = Math.min(Math.max(previousAttempts, 0), 20);
    long multiplier = 1L << exponent;
    try {
      Duration candidate = initialRetryDelay.multipliedBy(multiplier);
      return candidate.compareTo(maxRetryDelay) > 0 ? maxRetryDelay : candidate;
    } catch (ArithmeticException overflow) {
      return maxRetryDelay;
    }
  }
}
