package dev.agentvisibility.analysis.infrastructure;

import dev.agentvisibility.analysis.application.AnalysisClient;
import dev.agentvisibility.analysis.application.AnalysisReadModels;
import dev.agentvisibility.analysis.application.AnalysisClientException;
import dev.agentvisibility.shared.Json;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.time.Duration;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

@Component
public class HttpAnalysisClient implements AnalysisClient {
  private static final Set<Integer> TRANSIENT_STATUSES =
      Set.of(408, 425, 429, 500, 502, 503, 504);
  private static final Pattern REQUEST_ID = Pattern.compile("^[A-Za-z0-9._:-]{1,128}$");

  private final AnalysisServiceSettings settings;
  private final Json json;
  private final HttpClient client;
  private final Sleeper sleeper;

  @Autowired
  public HttpAnalysisClient(AnalysisServiceSettings settings, Json json) {
    this(
        settings,
        json,
        HttpClient.newBuilder()
            .connectTimeout(settings.connectTimeout())
            .followRedirects(HttpClient.Redirect.NEVER)
            .build(),
        duration -> Thread.sleep(duration.toMillis()));
  }

  @Override
  public AnalysisHealth readiness(String requestId) {
    return get("/internal/v1/analysis/health/ready", requestId, AnalysisHealth.class);
  }

  @Override
  public AnalysisContextReference createContext(
      CreateAnalysisContextCommand command, String requestId) {
    requireCommand(command, "command");
    return post(
        "/internal/v1/analysis/contexts",
        command,
        requestId,
        AnalysisContextReference.class);
  }

  HttpAnalysisClient(
      AnalysisServiceSettings settings, Json json, HttpClient client, Sleeper sleeper) {
    this.settings = settings;
    this.json = json;
    this.client = client;
    this.sleeper = sleeper;
  }

  @Override
  public AnalysisBatchSummary createBatch(
      CreateAnalysisBatchCommand command, String requestId) {
    requireCommand(command, "command");
    return post("/internal/v1/analysis/batches", command, requestId, AnalysisBatchSummary.class);
  }

  @Override
  public AnalysisBatchDetail getBatch(UUID batchId, String requestId) {
    requireCommand(batchId, "batchId");
    return get(
        "/internal/v1/analysis/batches/" + batchId, requestId, AnalysisBatchDetail.class);
  }

  @Override
  public MetricSnapshotReference createMetricSnapshot(CreateMetricSnapshotCommand command, String requestId) {
    requireCommand(command, "command");
    return post("/internal/v1/analysis/metric-snapshots", command, requestId, MetricSnapshotReference.class);
  }

  private static String snapshotPath(UUID id) {
    requireCommand(id, "snapshotId");
    return "/internal/v1/analysis/metric-snapshots/" + id;
  }

  private static String page(int limit, String cursor) {
    if (limit < 1 || limit > 100) throw new IllegalArgumentException("Invalid page size");
    if (cursor != null && cursor.length() > 4096) throw new IllegalArgumentException("Invalid cursor");
    return "?limit=" + limit + (cursor == null ? "" : "&cursor=" + java.net.URLEncoder.encode(cursor, java.nio.charset.StandardCharsets.UTF_8));
  }

  @Override
  public AnalysisReadModels.MetricSnapshotDetailResponse snapshot(UUID id, String requestId) {
    return get(snapshotPath(id), requestId, AnalysisReadModels.MetricSnapshotDetailResponse.class);
  }
  @Override
  public AnalysisReadModels.SnapshotRunHistoryResponse runs(UUID id, int limit, String cursor, String requestId) {
    return get(snapshotPath(id) + "/runs" + page(limit, cursor), requestId, AnalysisReadModels.SnapshotRunHistoryResponse.class);
  }
  @Override
  public AnalysisReadModels.SnapshotRunDetailResponse run(UUID id, UUID runId, String requestId) {
    requireCommand(runId, "runId");
    return get(snapshotPath(id) + "/runs/" + runId, requestId, AnalysisReadModels.SnapshotRunDetailResponse.class);
  }
  @Override
  public AnalysisReadModels.EntityListResponse entities(UUID id, String requestId) {
    return get(snapshotPath(id) + "/entities", requestId, AnalysisReadModels.EntityListResponse.class);
  }
  @Override
  public AnalysisReadModels.EntityDetailResponse entity(UUID id, UUID entityId, String requestId) {
    requireCommand(entityId, "entityId");
    return get(snapshotPath(id) + "/entities/" + entityId, requestId, AnalysisReadModels.EntityDetailResponse.class);
  }
  @Override
  public AnalysisReadModels.EvidenceHistoryResponse evidence(UUID id, int limit, String cursor, String requestId) {
    return get(snapshotPath(id) + "/evidence" + page(limit, cursor), requestId, AnalysisReadModels.EvidenceHistoryResponse.class);
  }

  @Override
  public AnalysisReadModels.SourcesResponse sources(UUID id, String requestId) {
    return get(snapshotPath(id) + "/sources", requestId, AnalysisReadModels.SourcesResponse.class);
  }

  private <T> T get(String path, String requestId, Class<T> responseType) {
    requireRequestId(requestId);
    requireEnabled(requestId);
    AnalysisClientException lastFailure = null;
    for (int attempt = 1; attempt <= settings.getMaxAttempts(); attempt++) {
      try {
        return send("GET", path, null, requestId, responseType);
      } catch (AnalysisClientException failure) {
        lastFailure = failure;
        if (attempt == settings.getMaxAttempts() || !isTransient(failure)) throw failure;
        sleepBeforeRetry(requestId);
      }
    }
    throw lastFailure;
  }

  @Override
  public AnalysisBatchSummary retryBatch(
      UUID batchId, RetryAnalysisBatchCommand command, String requestId) {
    requireCommand(batchId, "batchId");
    requireCommand(command, "command");
    return post(
        "/internal/v1/analysis/batches/" + batchId + "/retry",
        command,
        requestId,
        AnalysisBatchSummary.class);
  }

  private <T> T post(
      String path, Object command, String requestId, Class<T> responseType) {
    requireRequestId(requestId);
    requireEnabled(requestId);
    return send("POST", path, json.write(command), requestId, responseType);
  }

  private <T> T send(
      String method, String path, String body, String requestId, Class<T> responseType) {
    HttpRequest.Builder request =
        HttpRequest.newBuilder(endpoint(path))
            .timeout(settings.requestTimeout())
            .header("Accept", "application/json")
            .header("Authorization", "Bearer " + settings.internalToken())
            .header("X-Request-ID", requestId);
    if (body == null) {
      request.GET();
    } else {
      request
          .header("Content-Type", "application/json")
          .method(method, HttpRequest.BodyPublishers.ofString(body));
    }

    try {
      HttpResponse<String> response =
          client.send(request.build(), HttpResponse.BodyHandlers.ofString());
      String responseRequestId =
          response.headers().firstValue("X-Request-ID").orElse(requestId);
      if (response.statusCode() < 200 || response.statusCode() >= 300) {
        throw httpFailure(response, responseRequestId);
      }
      try {
        return json.read(response.body(), responseType);
      } catch (IllegalArgumentException invalid) {
        throw new AnalysisClientException(
            AnalysisClientException.Kind.INVALID_RESPONSE,
            "Analysis service returned an invalid response",
            response.statusCode(),
            null,
            responseRequestId,
            invalid);
      }
    } catch (HttpTimeoutException timeout) {
      throw new AnalysisClientException(
          AnalysisClientException.Kind.TIMEOUT,
          "Analysis service request timed out",
          null,
          null,
          requestId,
          timeout);
    } catch (IOException transport) {
      throw new AnalysisClientException(
          AnalysisClientException.Kind.TRANSPORT,
          "Analysis service is unavailable",
          null,
          null,
          requestId,
          transport);
    } catch (InterruptedException interrupted) {
      Thread.currentThread().interrupt();
      throw new AnalysisClientException(
          AnalysisClientException.Kind.TRANSPORT,
          "Analysis service request was interrupted",
          null,
          null,
          requestId,
          interrupted);
    }
  }

  private AnalysisClientException httpFailure(
      HttpResponse<String> response, String responseRequestId) {
    String errorCode = null;
    try {
      var envelope = json.tree(response.body());
      var code = envelope.path("error").path("code");
      if (code.isTextual()) errorCode = code.asText();
    } catch (IllegalArgumentException ignored) {
      // Non-success bodies are deliberately not echoed or trusted.
    }
    return new AnalysisClientException(
        AnalysisClientException.Kind.HTTP,
        "Analysis service rejected the request with HTTP " + response.statusCode(),
        response.statusCode(),
        errorCode,
        responseRequestId,
        null);
  }

  private boolean isTransient(AnalysisClientException failure) {
    return failure.kind() == AnalysisClientException.Kind.TIMEOUT
        || failure.kind() == AnalysisClientException.Kind.TRANSPORT
        || (failure.kind() == AnalysisClientException.Kind.HTTP
            && failure.status() != null
            && TRANSIENT_STATUSES.contains(failure.status()));
  }

  private void sleepBeforeRetry(String requestId) {
    try {
      sleeper.sleep(settings.getRetryBackoff());
    } catch (InterruptedException interrupted) {
      Thread.currentThread().interrupt();
      throw new AnalysisClientException(
          AnalysisClientException.Kind.TRANSPORT,
          "Analysis service retry was interrupted",
          null,
          null,
          requestId,
          interrupted);
    }
  }

  private URI endpoint(String path) {
    String base = settings.url().toString().replaceAll("/+$", "");
    return URI.create(base + path);
  }

  private void requireEnabled(String requestId) {
    if (!settings.enabled()) {
      throw new AnalysisClientException(
          AnalysisClientException.Kind.DISABLED,
          "Analysis service client is disabled",
          null,
          null,
          requestId,
          null);
    }
  }

  private static void requireRequestId(String requestId) {
    if (requestId == null || !REQUEST_ID.matcher(requestId).matches()) {
      throw new IllegalArgumentException("requestId must match the internal API contract");
    }
  }

  private static void requireCommand(Object value, String field) {
    if (value == null) throw new IllegalArgumentException(field + " must not be null");
  }

  @FunctionalInterface
  interface Sleeper {
    void sleep(Duration duration) throws InterruptedException;
  }
}
