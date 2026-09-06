package dev.agentvisibility.execution.domain;

import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.concurrent.ThreadLocalRandom;

public final class RetryPolicy {
  public boolean eligible(TransportResult result, int attempt, int maxAttempts) {
    if (attempt >= maxAttempts
        || result.outcome() != TransportResult.Outcome.HTTP_ERROR
        || result.httpStatus() == null) return false;
    int status = result.httpStatus();
    return status == 408 || status == 429 || (status >= 500 && status <= 599);
  }

  public Instant nextAttempt(TransportResult result, int attempt) {
    long bound = Math.min(60_000, 2_000L << Math.min(attempt - 1, 5));
    Instant backoff =
        result.finishedAt().plusMillis(ThreadLocalRandom.current().nextLong(bound / 2, bound + 1));
    String value = result.headers().get("retry-after");
    if (value == null) return backoff;
    try {
      Instant requested;
      try {
        requested = result.finishedAt().plusSeconds(Math.max(0, Long.parseLong(value.trim())));
      } catch (NumberFormatException e) {
        requested = ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant();
      }
      return requested.isAfter(backoff) ? requested : backoff;
    } catch (RuntimeException e) {
      return backoff;
    }
  }
}
