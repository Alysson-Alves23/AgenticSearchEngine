package dev.agentvisibility.execution.domain;

import java.time.Instant;
import java.util.Map;

public record TransportResult(
    Outcome outcome,
    Integer httpStatus,
    byte[] body,
    Map<String, String> headers,
    Instant finishedAt,
    Long elapsedMs) {
  public enum Outcome {
    RESPONSE,
    HTTP_ERROR,
    NETWORK_ERROR,
    TIMEOUT,
    INTERRUPTED,
    INTERNAL_ERROR
  }

  public boolean uncertain() {
    return outcome == Outcome.NETWORK_ERROR
        || outcome == Outcome.TIMEOUT
        || outcome == Outcome.INTERRUPTED;
  }
}
