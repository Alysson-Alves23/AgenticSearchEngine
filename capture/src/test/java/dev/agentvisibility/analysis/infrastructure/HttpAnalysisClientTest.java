package dev.agentvisibility.analysis.infrastructure;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchDetail;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisContextEntity;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisJobState;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisProfile;
import dev.agentvisibility.analysis.application.AnalysisClient.CreateAnalysisBatchCommand;
import dev.agentvisibility.analysis.application.AnalysisClient.CreateAnalysisContextCommand;
import dev.agentvisibility.analysis.application.AnalysisClient.RetryAnalysisBatchCommand;
import dev.agentvisibility.analysis.application.AnalysisClientException;
import dev.agentvisibility.shared.Json;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class HttpAnalysisClientTest {
  private static final String TOKEN = "internal-analysis-secret";
  private static final UUID BATCH_ID =
      UUID.fromString("20000000-0000-0000-0000-000000000071");
  private static final UUID CONTEXT_ID =
      UUID.fromString("40000000-0000-0000-0000-000000000071");
  private static final UUID RUN_ID =
      UUID.fromString("10000000-0000-0000-0000-000000000071");
  private HttpServer server;
  private Json json;

  @BeforeEach
  void setUp() throws IOException {
    server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
    server.start();
    json =
        new Json(
            new ObjectMapper()
                .findAndRegisterModules()
                .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS));
  }

  @AfterEach
  void tearDown() {
    server.stop(0);
  }

  @Test
  void createsExactMetricScopeThroughAuthenticatedBoundary() {
    AtomicReference<String> body = new AtomicReference<>();
    AtomicReference<String> auth = new AtomicReference<>();
    server.createContext("/internal/v1/analysis/metric-snapshots", exchange -> {
      body.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
      auth.set(exchange.getRequestHeaders().getFirst("Authorization"));
      reply(exchange, 201, json.write(new dev.agentvisibility.analysis.application.AnalysisClient.MetricSnapshotReference(
          BATCH_ID, "a".repeat(64), "1.0", "visibility-metrics", "1.0.0", List.of(RUN_ID))));
    });
    var result = client(1).createMetricSnapshot(
        new dev.agentvisibility.analysis.application.AnalysisClient.CreateMetricSnapshotCommand(List.of(RUN_ID)),
        "metric-command");
    assertThat(result.metricSnapshotId()).isEqualTo(BATCH_ID);
    assertThat(result.consolidatedAnalysisIds()).containsExactly(RUN_ID);
    assertThat(json.tree(body.get()).path("consolidated_analysis_ids").get(0).asText()).isEqualTo(RUN_ID.toString());
    assertThat(auth.get()).isEqualTo("Bearer " + TOKEN);
  }

  @Test
  void createsBatchWithTypedSnakeCaseContractAndCorrelationHeaders() {
    AtomicReference<String> method = new AtomicReference<>();
    AtomicReference<String> authorization = new AtomicReference<>();
    AtomicReference<String> requestId = new AtomicReference<>();
    AtomicReference<String> body = new AtomicReference<>();
    server.createContext(
        "/internal/v1/analysis/batches",
        exchange -> {
          method.set(exchange.getRequestMethod());
          authorization.set(exchange.getRequestHeaders().getFirst("Authorization"));
          requestId.set(exchange.getRequestHeaders().getFirst("X-Request-ID"));
          body.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
          reply(exchange, 202, batchSummary("PENDING"));
        });

    var result = client(1).createBatch(command(), "request-java-71");

    assertThat(result.analysisBatchId()).isEqualTo(BATCH_ID);
    assertThat(result.status()).isEqualTo(AnalysisJobState.PENDING);
    assertThat(method.get()).isEqualTo("POST");
    assertThat(authorization.get()).isEqualTo("Bearer " + TOKEN);
    assertThat(requestId.get()).isEqualTo("request-java-71");
    var request = json.tree(body.get());
    assertThat(request.path("external_execution_id").asText()).isEqualTo("execution-71");
    assertThat(request.path("analysis_context_id").asText()).isEqualTo(CONTEXT_ID.toString());
    assertThat(request.path("analysis_context_sha256").asText()).isEqualTo("b".repeat(64));
    assertThat(request.path("run_ids").get(0).asText()).isEqualTo(RUN_ID.toString());
    assertThat(request.path("analysis_profile").path("schema_version").asText())
        .isEqualTo("analysis-profile/1.0");
    assertThat(request.path("max_attempts").asInt()).isEqualTo(4);
  }

  @Test
  void checksPythonReadinessThroughTheSameCorrelatedBoundary() {
    AtomicReference<String> requestId = new AtomicReference<>();
    server.createContext(
        "/internal/v1/analysis/health/ready",
        exchange -> {
          requestId.set(exchange.getRequestHeaders().getFirst("X-Request-ID"));
          reply(exchange, 200, "{\"status\":\"ok\"}");
        });

    var health = client(1).readiness("request-ready-71");

    assertThat(health.status()).isEqualTo("ok");
    assertThat(requestId).hasValue("request-ready-71");
  }

  @Test
  void createsImmutableAnalysisContextThroughTheTypedBoundary() {
    AtomicReference<String> body = new AtomicReference<>();
    server.createContext(
        "/internal/v1/analysis/contexts",
        exchange -> {
          body.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
          reply(
              exchange,
              201,
              "{\"context_id\":\"%s\",\"schema_version\":\"analysis-context/1.0\",\"context_sha256\":\"%s\"}"
                  .formatted(CONTEXT_ID, "b".repeat(64)));
        });
    var command =
        new CreateAnalysisContextCommand(
            "analysis-context/1.0",
            "pt-BR",
            List.of(
                new AnalysisContextEntity(
                    UUID.fromString("50000000-0000-0000-0000-000000000081"),
                    "ALLEAD",
                    List.of("Allead Engine"),
                    List.of("allead.com.br"))));

    var context = client(1).createContext(command, "request-context-81");

    assertThat(context.contextId()).isEqualTo(CONTEXT_ID);
    assertThat(context.contextSha256()).isEqualTo("b".repeat(64));
    var request = json.tree(body.get());
    assertThat(request.path("schema_version").asText()).isEqualTo("analysis-context/1.0");
    assertThat(request.path("language").asText()).isEqualTo("pt-BR");
    assertThat(request.path("entities").get(0).path("canonical_name").asText())
        .isEqualTo("ALLEAD");
    assertThat(request.path("entities").get(0).path("aliases").get(0).asText())
        .isEqualTo("Allead Engine");
  }

  @Test
  void readsDetailedBatchAndRetriesOnlyTransientGetFailures() {
    AtomicInteger calls = new AtomicInteger();
    server.createContext(
        "/internal/v1/analysis/batches/" + BATCH_ID,
        exchange -> {
          if (calls.incrementAndGet() == 1) {
            reply(
                exchange,
                503,
                "{\"error\":{\"code\":\"analysis_runtime_unavailable\"}}");
          } else {
            reply(exchange, 200, batchDetail());
          }
        });

    AnalysisBatchDetail result = client(3).getBatch(BATCH_ID, "request-get-71");

    assertThat(calls).hasValue(2);
    assertThat(result.analysisContextId()).isEqualTo(CONTEXT_ID);
    assertThat(result.resolvedProfileSha256()).isEqualTo("c".repeat(64));
    assertThat(result.items()).singleElement().satisfies(item -> {
      assertThat(item.runId()).isEqualTo(RUN_ID);
      assertThat(item.status()).isEqualTo(AnalysisJobState.SUCCEEDED);
      assertThat(item.consolidatedAnalysisId()).isNotNull();
    });
  }

  @Test
  void postIsNotRetriedAndProviderErrorsAreSanitized() {
    AtomicInteger calls = new AtomicInteger();
    server.createContext(
        "/internal/v1/analysis/batches/" + BATCH_ID + "/retry",
        exchange -> {
          calls.incrementAndGet();
          exchange.getResponseHeaders().add("X-Request-ID", "python-request-72");
          reply(
              exchange,
              503,
              "{\"error\":{\"code\":\"analysis_runtime_unavailable\",\"message\":\"do not expose this\"}}");
        });

    assertThatThrownBy(
            () ->
                client(3)
                    .retryBatch(
                        BATCH_ID,
                        new RetryAnalysisBatchCommand("execution-71-retry-1"),
                        "request-retry-71"))
        .isInstanceOfSatisfying(
            AnalysisClientException.class,
            failure -> {
              assertThat(failure.kind()).isEqualTo(AnalysisClientException.Kind.HTTP);
              assertThat(failure.status()).isEqualTo(503);
              assertThat(failure.errorCode()).isEqualTo("analysis_runtime_unavailable");
              assertThat(failure.requestId()).isEqualTo("python-request-72");
              assertThat(failure.getMessage()).doesNotContain(TOKEN, "do not expose this");
            });
    assertThat(calls).hasValue(1);
  }

  @Test
  void rejectsMalformedSuccessInsteadOfTreatingItAsAnEmptyResult() {
    server.createContext(
        "/internal/v1/analysis/batches/" + BATCH_ID,
        exchange -> reply(exchange, 200, "{not-json"));

    assertThatThrownBy(() -> client(1).getBatch(BATCH_ID, "request-invalid-71"))
        .isInstanceOfSatisfying(
            AnalysisClientException.class,
            failure ->
                assertThat(failure.kind())
                    .isEqualTo(AnalysisClientException.Kind.INVALID_RESPONSE));
  }

  @Test
  void exposesTimeoutAsAVisibleTransientFailure() {
    server.createContext(
        "/internal/v1/analysis/batches/" + BATCH_ID,
        exchange -> {
          try {
            Thread.sleep(250);
            reply(exchange, 200, batchDetail());
          } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
          } catch (IOException disconnectedClient) {
            // Expected after the test client enforces its request timeout.
          }
        });
    AnalysisServiceSettings shortTimeout =
        new AnalysisServiceSettings(
            true,
            URI.create("http://127.0.0.1:" + server.getAddress().getPort()),
            TOKEN,
            Duration.ofSeconds(1),
            Duration.ofMillis(30),
            1,
            Duration.ZERO);

    assertThatThrownBy(
            () ->
                new HttpAnalysisClient(shortTimeout, json)
                    .getBatch(BATCH_ID, "request-timeout-71"))
        .isInstanceOfSatisfying(
            AnalysisClientException.class,
            failure -> {
              assertThat(failure.kind()).isEqualTo(AnalysisClientException.Kind.TIMEOUT);
              assertThat(failure.requestId()).isEqualTo("request-timeout-71");
            });
  }

  @Test
  void disabledClientFailsBeforeNetworkAndSettingsNeverPrintTheToken() {
    AnalysisServiceSettings disabled = settings(false, 3);
    HttpAnalysisClient client = new HttpAnalysisClient(disabled, json);

    assertThatThrownBy(() -> client.getBatch(BATCH_ID, "request-disabled-71"))
        .isInstanceOfSatisfying(
            AnalysisClientException.class,
            failure -> assertThat(failure.kind()).isEqualTo(AnalysisClientException.Kind.DISABLED));
    assertThat(disabled.toString()).contains("<redacted>").doesNotContain(TOKEN);
  }

  @Test
  void rejectsInvalidCorrelationIdBeforeSendingIt() {
    assertThatThrownBy(() -> client(1).readiness("contains spaces"))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("internal API contract");
  }

  private HttpAnalysisClient client(int maxAttempts) {
    return new HttpAnalysisClient(settings(true, maxAttempts), json);
  }

  private AnalysisServiceSettings settings(boolean enabled, int maxAttempts) {
    return new AnalysisServiceSettings(
        enabled,
        URI.create("http://127.0.0.1:" + server.getAddress().getPort()),
        TOKEN,
        Duration.ofSeconds(1),
        Duration.ofSeconds(2),
        maxAttempts,
        Duration.ofMillis(1));
  }

  private CreateAnalysisBatchCommand command() {
    return new CreateAnalysisBatchCommand(
        "execution-71",
        CONTEXT_ID,
        "b".repeat(64),
        List.of(RUN_ID),
        new AnalysisProfile(
            "analysis-profile/1.0",
            List.of(
                "citation_attribution",
                "entity_mention",
                "perception",
                "ranking",
                "recommendation")),
        4);
  }

  private String batchSummary(String status) {
    return """
        {
          "analysis_batch_id":"%s",
          "external_execution_id":"execution-71",
          "status":"%s",
          "total_items":1,
          "succeeded_items":0,
          "failed_items":0,
          "created_at":"2026-09-11T12:00:00Z",
          "started_at":null,
          "finished_at":null
        }
        """
        .formatted(BATCH_ID, status);
  }

  private String batchDetail() {
    return """
        {
          "analysis_batch_id":"%s",
          "external_execution_id":"execution-71",
          "status":"SUCCEEDED",
          "total_items":1,
          "succeeded_items":1,
          "failed_items":0,
          "created_at":"2026-09-11T12:00:00Z",
          "started_at":"2026-09-11T12:00:01Z",
          "finished_at":"2026-09-11T12:00:02Z",
          "analysis_context_id":"%s",
          "analysis_context_sha256":"%s",
          "analysis_profile":{"schema_version":"analysis-profile/1.0","analyzers":["citation_attribution","entity_mention","perception","ranking","recommendation"]},
          "resolved_profile_sha256":"%s",
          "items":[{
            "item_id":"30000000-0000-0000-0000-000000000071",
            "run_id":"%s",
            "status":"SUCCEEDED",
            "attempt_count":1,
            "max_attempts":3,
            "available_at":"2026-09-11T12:00:00Z",
            "last_error_code":null,
            "last_error_summary":null,
            "consolidated_analysis_id":"50000000-0000-0000-0000-000000000071",
            "started_at":"2026-09-11T12:00:01Z",
            "finished_at":"2026-09-11T12:00:02Z",
            "updated_at":"2026-09-11T12:00:02Z"
          }]
        }
        """
        .formatted(BATCH_ID, CONTEXT_ID, "b".repeat(64), "c".repeat(64), RUN_ID);
  }

  private static void reply(HttpExchange exchange, int status, String body) throws IOException {
    byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
    exchange.getResponseHeaders().add("Content-Type", "application/json");
    exchange.sendResponseHeaders(status, bytes.length);
    exchange.getResponseBody().write(bytes);
    exchange.close();
  }
}
