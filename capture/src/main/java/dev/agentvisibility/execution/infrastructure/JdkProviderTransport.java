package dev.agentvisibility.execution.infrastructure;

import dev.agentvisibility.execution.application.ProviderTransport;
import dev.agentvisibility.execution.domain.TransportResult;
import dev.agentvisibility.execution.domain.TransportResult.Outcome;
import dev.agentvisibility.provider.application.ProviderAdapter.PreparedRequest;
import java.net.http.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.springframework.stereotype.Component;

@Component
public class JdkProviderTransport implements ProviderTransport {
  private final HttpClient client =
      HttpClient.newBuilder()
          .connectTimeout(Duration.ofSeconds(10))
          .followRedirects(HttpClient.Redirect.NEVER)
          .build();

  public TransportResult send(PreparedRequest request, String credential, int timeoutSeconds) {
    long started = System.nanoTime();
    try {
      HttpRequest.Builder builder =
          HttpRequest.newBuilder(request.endpoint())
              .timeout(Duration.ofSeconds(timeoutSeconds))
              .POST(HttpRequest.BodyPublishers.ofByteArray(request.body()));
      request.headers().forEach(builder::header);
      switch (request.authentication()) {
        case BEARER -> builder.header("Authorization", "Bearer " + credential);
        case GOOGLE_API_KEY -> builder.header("x-goog-api-key", credential);
      }
      var pending = client.sendAsync(builder.build(), HttpResponse.BodyHandlers.ofByteArray());
      HttpResponse<byte[]> response;
      try {
        response = pending.get(timeoutSeconds, TimeUnit.SECONDS);
      } catch (TimeoutException e) {
        pending.cancel(true);
        return failure(Outcome.TIMEOUT, started);
      } catch (InterruptedException e) {
        pending.cancel(true);
        throw e;
      }
      Map<String, String> headers = new TreeMap<>();
      response
          .headers()
          .map()
          .forEach((k, v) -> headers.put(k.toLowerCase(Locale.ROOT), String.join(", ", v)));
      return new TransportResult(
          response.statusCode() >= 200 && response.statusCode() < 300
              ? Outcome.RESPONSE
              : Outcome.HTTP_ERROR,
          response.statusCode(),
          response.body(),
          Map.copyOf(headers),
          Instant.now(),
          elapsed(started));
    } catch (InterruptedException e) {
      Thread.currentThread().interrupt();
      return failure(Outcome.INTERRUPTED, started);
    } catch (ExecutionException e) {
      return failure(
          e.getCause() instanceof HttpTimeoutException ? Outcome.TIMEOUT : Outcome.NETWORK_ERROR,
          started);
    }
  }

  private long elapsed(long started) {
    return Duration.ofNanos(System.nanoTime() - started).toMillis();
  }

  private TransportResult failure(Outcome outcome, long started) {
    return new TransportResult(outcome, null, null, Map.of(), Instant.now(), elapsed(started));
  }
}
