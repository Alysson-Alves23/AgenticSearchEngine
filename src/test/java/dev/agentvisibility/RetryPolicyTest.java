package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import dev.agentvisibility.execution.domain.*;
import java.time.*;
import java.util.Map;
import org.junit.jupiter.api.Test;

class RetryPolicyTest {
  private final RetryPolicy policy = new RetryPolicy();

  private TransportResult response(int status, Map<String, String> headers) {
    return new TransportResult(
        TransportResult.Outcome.HTTP_ERROR,
        status,
        new byte[0],
        headers,
        Instant.parse("2026-09-06T12:00:00Z"),
        5L);
  }

  @Test
  void retriesOnlyExplicitTransientHttpFailuresWithinBudget() {
    for (int status : new int[] {408, 429, 500, 503, 599})
      assertThat(policy.eligible(response(status, Map.of()), 1, 3)).isTrue();
    for (int status : new int[] {400, 401, 403, 404, 422})
      assertThat(policy.eligible(response(status, Map.of()), 1, 3)).isFalse();
    assertThat(policy.eligible(response(500, Map.of()), 3, 3)).isFalse();
    for (var outcome :
        new TransportResult.Outcome[] {
          TransportResult.Outcome.TIMEOUT,
          TransportResult.Outcome.NETWORK_ERROR,
          TransportResult.Outcome.INTERRUPTED
        })
      assertThat(
              policy.eligible(
                  new TransportResult(outcome, null, null, Map.of(), Instant.now(), null), 1, 3))
          .isFalse();
  }

  @Test
  void retryAfterDateIsLowerBoundAndMalformedValueFallsBackToJitter() {
    var result = response(429, Map.of("retry-after", "Sun, 6 Sep 2026 12:02:00 GMT"));
    assertThat(policy.nextAttempt(result, 1)).isEqualTo(Instant.parse("2026-09-06T12:02:00Z"));
    var malformed = response(500, Map.of("retry-after", "invalid"));
    assertThat(policy.nextAttempt(malformed, 1))
        .isBetween(malformed.finishedAt().plusSeconds(1), malformed.finishedAt().plusSeconds(2));
  }
}
