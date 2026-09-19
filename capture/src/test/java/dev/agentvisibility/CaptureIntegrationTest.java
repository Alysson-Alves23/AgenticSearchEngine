package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import com.sun.net.httpserver.*;
import dev.agentvisibility.evidence.application.*;
import dev.agentvisibility.execution.application.*;
import dev.agentvisibility.execution.domain.*;
import dev.agentvisibility.probe.application.*;
import dev.agentvisibility.probe.domain.ProbeSpecification;
import dev.agentvisibility.probe.domain.ProbeSpecification.*;
import dev.agentvisibility.provider.application.*;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.*;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.*;

@Testcontainers
@ActiveProfiles("test")
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class CaptureIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  private static final String SECRET = "test-credential-DO-NOT-PERSIST";
  private static final String SUCCESS =
      "{ \"id\":\"resp_fixture\","
          + " \"status\":\"completed\",\"model\":\"reported-model\",\"usage\":{\"input_tokens\":10,\"output_tokens\":2},\"output\":[{\"text\":\"example\",\"annotations\":[{\"url\":\"https://example.org\"}]}]"
          + " }";

  record Reply(
      int status, String body, long delayMs, Map<String, String> headers, boolean disconnect) {}

  private static final AtomicReference<Reply> REPLY = new AtomicReference<>();
  private static final AtomicReference<byte[]> REQUEST = new AtomicReference<>();
  private static final AtomicInteger CALLS = new AtomicInteger();
  private static final AtomicReference<String> GOOGLE_KEY = new AtomicReference<>();
  private static final AtomicReference<String> GOOGLE_AUTHORIZATION = new AtomicReference<>();
  private static final AtomicReference<String> GOOGLE_PATH = new AtomicReference<>();
  private static final HttpServer STUB = startServer();

  private static HttpServer startServer() {
    try {
      HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
      server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
      server.createContext(
          "/v1/responses",
          exchange -> {
            CALLS.incrementAndGet();
            REQUEST.set(exchange.getRequestBody().readAllBytes());
            Reply reply = REPLY.get();
            if (reply.disconnect()) {
              exchange.close();
              return;
            }
            try {
              Thread.sleep(reply.delayMs());
              reply.headers().forEach((k, v) -> exchange.getResponseHeaders().add(k, v));
              exchange.getResponseHeaders().add("Content-Type", "application/json");
              byte[] bytes = reply.body().getBytes(StandardCharsets.UTF_8);
              exchange.sendResponseHeaders(reply.status(), bytes.length);
              exchange.getResponseBody().write(bytes);
            } catch (InterruptedException e) {
              Thread.currentThread().interrupt();
            } catch (IOException ignored) {
              /* Client timeout intentionally closes this response. */
            } finally {
              exchange.close();
            }
          });
      server.createContext(
          "/v1beta/models/",
          exchange -> {
            CALLS.incrementAndGet();
            REQUEST.set(exchange.getRequestBody().readAllBytes());
            GOOGLE_KEY.set(exchange.getRequestHeaders().getFirst("x-goog-api-key"));
            GOOGLE_AUTHORIZATION.set(exchange.getRequestHeaders().getFirst("Authorization"));
            GOOGLE_PATH.set(exchange.getRequestURI().toString());
            Reply reply = REPLY.get();
            byte[] bytes = reply.body().getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "application/json");
            exchange.getResponseHeaders().set("x-goog-api-key", SECRET);
            exchange.sendResponseHeaders(reply.status(), bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
          });
      server.start();
      return server;
    } catch (IOException e) {
      throw new ExceptionInInitializerError(e);
    }
  }

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) {
    registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
    registry.add("spring.datasource.username", POSTGRES::getUsername);
    registry.add("spring.datasource.password", POSTGRES::getPassword);
    registry.add(
        "capture.openai-endpoint",
        () -> "http://127.0.0.1:" + STUB.getAddress().getPort() + "/v1/responses");
    registry.add("capture.credentials.default", () -> SECRET);
    registry.add("capture.credentials.gemini", () -> SECRET);
    registry.add(
        "capture.gemini-endpoint",
        () -> "http://127.0.0.1:" + STUB.getAddress().getPort() + "/v1beta/models");
    registry.add("capture.timeout-seconds", () -> 1);
  }

  @Autowired JdbcTemplate jdbc;
  @Autowired ProbeService probes;
  @Autowired CatalogService catalog;
  @Autowired ExecutionTransactions transactions;
  @Autowired ExecuteJob execute;
  @Autowired ProviderRegistry adapters;
  @Autowired CaptureQueries queries;
  @Autowired ArtifactSanitizer sanitizer;
  @Autowired Json json;
  @Autowired TestRestTemplate http;
  UUID revision;

  record Browser(String cookie, String csrfHeader, String csrfToken) {
    HttpHeaders headers() {
      HttpHeaders headers = new HttpHeaders();
      headers.set(HttpHeaders.COOKIE, cookie);
      headers.set(csrfHeader, csrfToken);
      return headers;
    }
  }

  @BeforeEach
  void reset() {
    jdbc.execute(
        "TRUNCATE"
            + " probe_runs,execution_attempts,probe_artifacts,probe_jobs,probe_requests,query_revisions,queries,credential_limits,models"
            + " CASCADE");
    jdbc.update("UPDATE providers SET active=true");
    jdbc.update("UPDATE surfaces SET active=true");
    catalog.save(new CatalogRepository.Model("openai", "responses-api", "test-model", true, true));
    revision =
        probes.createQuery("Which products are suitable for a small Brazilian business?").id();
    REPLY.set(new Reply(200, SUCCESS, 0, Map.of("x-request-id", "req_test"), false));
    CALLS.set(0);
  }

  @AfterAll
  static void closeServer() {
    STUB.stop(0);
  }

  ProbeSpecification spec(int repetitions, SearchMode mode) {
    return new ProbeSpecification(
        revision,
        List.of(new ExecutionTarget("openai", "responses-api", "test-model", "default")),
        repetitions,
        new Protocol("organic-recommendation", "1.0", null, mode, 512),
        new LocaleContext("pt-BR", "BR", "America/Sao_Paulo", null, null));
  }

  ProbeRepository.Submission submit(int repetitions) {
    return probes.submit(UUID.randomUUID().toString(), spec(repetitions, SearchMode.AUTO));
  }

  ReservedJob claim() {
    return transactions.reserve("test-worker").orElseThrow();
  }

  String state(UUID id) {
    return (String) queries.job(id).get("state");
  }

  Map<String, Object> onlyRun(UUID jobId) {
    return queries.runs(null, jobId, null, 50, 0).getFirst();
  }

  Browser browser() {
    var csrf = http.getForEntity("/api/v1/auth/csrf", String.class);
    var csrfBody = json.tree(csrf.getBody());
    String csrfCookie = responseCookie(csrf, "XSRF-TOKEN");
    HttpHeaders headers = new HttpHeaders();
    headers.set(HttpHeaders.COOKIE, csrfCookie);
    headers.set(csrfBody.path("headerName").asText(), csrfBody.path("token").asText());
    headers.setContentType(MediaType.APPLICATION_JSON);
    String suffix = UUID.randomUUID().toString();
    var registration =
        http.exchange(
            "/api/v1/auth/register",
            HttpMethod.POST,
            new HttpEntity<>(
                Map.of(
                    "email",
                    "capture-" + suffix + "@example.test",
                    "password",
                    "correct-horse-battery-staple",
                    "displayName",
                    "Capture Test",
                    "organizationName",
                    "Capture Test Organization " + suffix),
                headers),
            String.class);
    assertThat(registration.getStatusCode()).isEqualTo(HttpStatus.CREATED);
    String sessionCookie = responseCookie(registration, "ALLEAD_SESSION");
    HttpHeaders authenticated = new HttpHeaders();
    authenticated.set(HttpHeaders.COOKIE, sessionCookie);
    var refreshedCsrf =
        http.exchange(
            "/api/v1/auth/csrf",
            HttpMethod.GET,
            new HttpEntity<>(authenticated),
            String.class);
    var refreshedBody = json.tree(refreshedCsrf.getBody());
    String refreshedCookie = responseCookie(refreshedCsrf, "XSRF-TOKEN");
    return new Browser(
        sessionCookie + "; " + refreshedCookie,
        refreshedBody.path("headerName").asText(),
        refreshedBody.path("token").asText());
  }

  <T> ResponseEntity<T> get(String path, Class<T> type, Browser browser) {
    return http.exchange(path, HttpMethod.GET, new HttpEntity<>(browser.headers()), type);
  }

  String responseCookie(ResponseEntity<?> response, String name) {
    return response.getHeaders().getOrEmpty(HttpHeaders.SET_COOKIE).stream()
        .filter(value -> value.startsWith(name + "="))
        .map(value -> value.substring(0, value.indexOf(';')))
        .findFirst()
        .orElseThrow();
  }

  ProviderAdapter.PreparedRequest prepared(ReservedJob job) {
    Snapshot snapshot = json.read(job.snapshot(), Snapshot.class);
    return adapters.resolve(snapshot.target()).prepare(snapshot);
  }

  @Test
  void migrationsHealthAndFullHttpFlowPreserveBytes() {
    assertThat(
            jdbc.queryForObject(
                "SELECT count(*) FROM flyway_schema_history WHERE success", Integer.class))
        .isEqualTo(11);
    assertThat(http.getForEntity("/actuator/health", String.class).getStatusCode())
        .isEqualTo(HttpStatus.OK);
    Browser browser = browser();
    HttpHeaders headers = browser.headers();
    headers.set("Idempotency-Key", "http-flow");
    var accepted =
        http.exchange(
            "/api/v1/probes",
            HttpMethod.POST,
            new HttpEntity<>(spec(1, SearchMode.AUTO), headers),
            String.class);
    assertThat(accepted.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
    ReservedJob job = claim();
    execute.execute(job);
    assertThat(state(job.id())).isEqualTo("COMPLETED");
    var run = onlyRun(job.id());
    UUID response = (UUID) run.get("response_artifact_id");
    UUID request = (UUID) run.get("request_artifact_id");
    assertThat(queries.body(response).body()).isEqualTo(SUCCESS.getBytes(StandardCharsets.UTF_8));
    assertThat(queries.body(request).body()).isEqualTo(REQUEST.get());
    assertThat(queries.body(response).sha256())
        .isEqualTo(Json.sha256(queries.body(response).body()));
    assertThat(run.get("record_sha256"))
        .isEqualTo(Json.sha256((String) run.get("canonical_record")));
    var record = json.tree(run.get("record").toString());
    assertThat(record.path("reported_model").asText()).isEqualTo("reported-model");
    assertThat(record.path("snapshot").path("target").path("model").asText())
        .isEqualTo("test-model");
    assertThat(record.path("usage").path("input_tokens").asInt()).isEqualTo(10);
    assertThat(((UUID) run.get("id")).version()).isEqualTo(7);
    assertThat(get("/api/v1/artifacts/" + response + "/body", byte[].class, browser).getBody())
        .isEqualTo(queries.body(response).body());
    assertThat(get("/api/v1/runs?jobId=" + job.id(), String.class, browser).getStatusCode())
        .isEqualTo(HttpStatus.OK);
    assertThat(get("/api/v1/jobs?limit=0", String.class, browser).getStatusCode())
        .isEqualTo(HttpStatus.BAD_REQUEST);
  }

  @Test
  void allSearchModesTranslateWithoutChangingQuery() {
    for (SearchMode mode : SearchMode.values()) {
      probes.submit("mode-" + mode, spec(1, mode));
      ReservedJob job = claim();
      execute.execute(job);
      var sent = json.tree(new String(REQUEST.get(), StandardCharsets.UTF_8));
      assertThat(sent.path("stream").asBoolean()).isFalse();
      assertThat(sent.path("store").asBoolean()).isFalse();
      assertThat(sent.has("previous_response_id")).isFalse();
      if (mode == SearchMode.OFF) assertThat(sent.has("tools")).isFalse();
      else
        assertThat(sent.path("tool_choice").asText())
            .isEqualTo(mode == SearchMode.AUTO ? "auto" : "required");
    }
  }

  @Test
  void concurrentIdempotencyCreatesOnlyOneRequestAndExpansion() throws Exception {
    catalog.save(
        new CatalogRepository.Model("openai", "responses-api", "second-model", true, true));
    var initial = spec(3, SearchMode.AUTO);
    var expanded =
        new ProbeSpecification(
            revision,
            List.of(
                initial.targets().getFirst(),
                new ExecutionTarget("openai", "responses-api", "second-model", "default")),
            3,
            initial.protocol(),
            initial.locale());
    try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
      var futures = new ArrayList<Future<ProbeRepository.Submission>>();
      for (int i = 0; i < 8; i++)
        futures.add(pool.submit(() -> probes.submit("same-key", expanded)));
      Set<UUID> ids = new HashSet<>();
      for (var f : futures) ids.add(f.get(20, TimeUnit.SECONDS).id());
      assertThat(ids).hasSize(1);
    }
    assertThat(jdbc.queryForObject("SELECT count(*) FROM probe_requests", Integer.class))
        .isEqualTo(1);
    assertThat(jdbc.queryForObject("SELECT count(*) FROM probe_jobs", Integer.class)).isEqualTo(6);
    assertThatThrownBy(() -> probes.submit("same-key", spec(2, SearchMode.AUTO)))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("different content");
  }

  @Test
  void invalidTargetRollsBackWholeRequestAndReturnsProblemDetails() {
    var s = spec(1, SearchMode.AUTO);
    var invalid =
        new ProbeSpecification(
            revision,
            List.of(
                s.targets().getFirst(),
                new ExecutionTarget("openai", "responses-api", "unknown", "default")),
            1,
            s.protocol(),
            s.locale());
    assertThatThrownBy(() -> probes.submit("invalid", invalid)).isInstanceOf(ApiException.class);
    assertThat(jdbc.queryForObject("SELECT count(*) FROM probe_requests", Integer.class)).isZero();
    assertThat(jdbc.queryForObject("SELECT count(*) FROM probe_jobs", Integer.class)).isZero();
    Browser browser = browser();
    var response =
        http.exchange(
            "/api/v1/probes",
            HttpMethod.POST,
            new HttpEntity<>(s, browser.headers()),
            String.class);
    assertThat(response.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);
    assertThat(response.getBody()).contains("\"errors\"", "\"detail\"", "\"status\"");
  }

  @Test
  void concurrentWorkersReserveDifferentJobsAndRespectGlobalConcurrency() throws Exception {
    submit(3);
    try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
      var one = pool.submit(() -> transactions.reserve("worker-a"));
      var two = pool.submit(() -> transactions.reserve("worker-b"));
      assertThat(one.get().orElseThrow().id()).isNotEqualTo(two.get().orElseThrow().id());
    }
    assertThat(transactions.reserve("worker-c")).isEmpty();
  }

  @Test
  void retryPreservesFirstRunAndReplicateIndex() {
    submit(1);
    REPLY.set(
        new Reply(
            429, "{\"error\":{\"message\":\"limited\"}}", 0, Map.of("Retry-After", "30"), false));
    ReservedJob first = claim();
    execute.execute(first);
    var original = onlyRun(first.id());
    assertThat(state(first.id())).isEqualTo("RETRY_WAIT");
    assertThat(transactions.reserve("too-early")).isEmpty();
    assertThat(
            jdbc.queryForObject(
                "SELECT available_at>clock_timestamp()+interval '25 seconds' FROM probe_jobs WHERE"
                    + " id=?",
                Boolean.class,
                first.id()))
        .isTrue();
    jdbc.update(
        "UPDATE probe_jobs SET available_at=clock_timestamp()-interval '1 second' WHERE id=?",
        first.id());
    REPLY.set(new Reply(200, SUCCESS, 0, Map.of(), false));
    ReservedJob second = claim();
    execute.execute(second);
    assertThat(second.attemptNumber()).isEqualTo(2);
    assertThat(second.replicateIndex()).isEqualTo(first.replicateIndex());
    assertThat(state(first.id())).isEqualTo("COMPLETED");
    assertThat(queries.runs(null, first.id(), null, 50, 0)).hasSize(2);
    assertThat(queries.run((UUID) original.get("id"))).isEqualTo(original);
  }

  @Test
  void unauthorizedInvalidJsonAndIncompleteAreTerminalButPreserved() {
    for (var reply :
        List.of(
            new Reply(401, "{\"error\":\"denied\"}", 0, Map.of(), false),
            new Reply(200, "not-json", 0, Map.of(), false),
            new Reply(200, "{\"id\":\"r\",\"status\":\"incomplete\"}", 0, Map.of(), false))) {
      submit(1);
      REPLY.set(reply);
      ReservedJob job = claim();
      execute.execute(job);
      assertThat(state(job.id())).isEqualTo("FAILED");
      assertThat(onlyRun(job.id()).get("response_artifact_id")).isNotNull();
    }
  }

  @Test
  void timeoutsAndNetworkFailuresHaveNoInventedResponseOrRetry() {
    for (var reply :
        List.of(
            new Reply(200, SUCCESS, 1500, Map.of(), false),
            new Reply(200, "", 0, Map.of(), true))) {
      submit(1);
      REPLY.set(reply);
      ReservedJob job = claim();
      execute.execute(job);
      var run = onlyRun(job.id());
      assertThat(state(job.id())).isEqualTo("FAILED");
      assertThat(run.get("response_artifact_id")).isNull();
      assertThat(run.get("http_status")).isNull();
      assertThat(run.get("outcome")).isIn("TIMEOUT", "NETWORK_ERROR");
      assertThat(json.tree(run.get("record").toString()).path("result_uncertain").asBoolean())
          .isTrue();
    }
  }

  @Test
  void expiredPreparedAttemptIsRecoveredAndStaleCompletionRejected() {
    submit(1);
    ReservedJob job = claim();
    assertThat(transactions.begin(job, prepared(job))).isTrue();
    jdbc.update(
        "UPDATE probe_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=?",
        job.id());
    assertThat(transactions.heartbeat(job)).isFalse();
    assertThat(transactions.recover()).isEqualTo(1);
    assertThat(transactions.recover()).isZero();
    var run = onlyRun(job.id());
    assertThat(run.get("outcome")).isEqualTo("INTERRUPTED");
    assertThat(run.get("elapsed_ms")).isNull();
    assertThat(run.get("http_status")).isNull();
    var result =
        new TransportResult(
            TransportResult.Outcome.RESPONSE,
            200,
            SUCCESS.getBytes(StandardCharsets.UTF_8),
            Map.of(),
            Instant.now(),
            1L);
    assertThat(
            transactions.complete(
                job, result, sanitizer.sanitize(result.body(), result.headers()), null, null, true))
        .isEmpty();
    assertThat(queries.runs(null, job.id(), null, 50, 0)).hasSize(1);
  }

  @Test
  void unpreparedLeaseRecoveryDoesNotInventAnAttempt() {
    submit(1);
    ReservedJob job = claim();
    jdbc.update(
        "UPDATE probe_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=?",
        job.id());
    transactions.recover();
    assertThat(state(job.id())).isEqualTo("PENDING");
    assertThat(queries.runs(null, job.id(), null, 50, 0)).isEmpty();
    assertThat(claim().attemptNumber()).isEqualTo(1);
  }

  @Test
  void unexpectedWorkerFailureFinalizesUnpreparedJob() {
    submit(1);
    ReservedJob job = claim();

    assertThat(transactions.failUnexpected(job, "WORKER_UNEXPECTED_EXCEPTION")).isTrue();
    assertThat(state(job.id())).isEqualTo("FAILED");
    assertThat(queries.runs(null, job.id(), null, 50, 0)).isEmpty();
  }

  @Test
  void cancellationBeforeExecutionAndBeforeRetry() {
    var first = submit(1);
    transactions.cancel(first.jobIds().getFirst());
    assertThat(transactions.reserve("w")).isEmpty();
    submit(1);
    ReservedJob job = claim();
    transactions.cancel(job.id());
    execute.execute(job);
    assertThat(CALLS.get()).isZero();
    assertThat(state(job.id())).isEqualTo("CANCELLED");
    submit(1);
    ReservedJob active = claim();
    assertThat(transactions.begin(active, prepared(active))).isTrue();
    transactions.cancel(active.id());
    var error =
        new TransportResult(
            TransportResult.Outcome.HTTP_ERROR,
            429,
            "{}".getBytes(StandardCharsets.UTF_8),
            Map.of(),
            Instant.now(),
            2L);
    transactions.complete(
        active, error, sanitizer.sanitize(error.body(), error.headers()), null, null, true);
    assertThat(state(active.id())).isEqualTo("CANCELLED");
    assertThat(queries.runs(null, active.id(), null, 50, 0)).hasSize(1);
  }

  @Test
  void rateBudgetIsPersistedAcrossWorkersAndResetAfterWindow() {
    submit(2);
    jdbc.update(
        "INSERT INTO credential_limits(profile_id,window_started_at,starts) VALUES"
            + " ('default',clock_timestamp(),10)");
    assertThat(transactions.reserve("one")).isEmpty();
    assertThat(transactions.reserve("two")).isEmpty();
    jdbc.update(
        "UPDATE credential_limits SET window_started_at=clock_timestamp()-interval '61 seconds'");
    assertThat(transactions.reserve("three")).isPresent();
  }

  @Test
  void secretsAreRemovedAndHistoricalObjectsCannotBeChanged() {
    submit(1);
    REPLY.set(
        new Reply(
            200,
            "{\"id\":\"r\",\"status\":\"completed\",\"api_key\":\""
                + SECRET
                + "\",\"output\":[{\"text\":\"Bearer "
                + SECRET
                + "\"}]}",
            0,
            Map.of("Set-Cookie", "session=private"),
            false));
    ReservedJob job = claim();
    execute.execute(job);
    var run = onlyRun(job.id());
    UUID artifact = (UUID) run.get("response_artifact_id");
    String body = new String(queries.body(artifact).body(), StandardCharsets.UTF_8);
    assertThat(body).doesNotContain(SECRET).contains("[REDACTED]");
    assertThat(queries.artifact(artifact).get("hash_scope")).isEqualTo("SANITIZED_BODY");
    assertThat(run.get("canonical_record").toString()).doesNotContain(SECRET);
    for (String sql :
        List.of(
            "UPDATE probe_runs SET outcome='OTHER'",
            "DELETE FROM probe_runs",
            "UPDATE probe_artifacts SET content_type='text/plain'",
            "DELETE FROM query_revisions"))
      assertThatThrownBy(() -> jdbc.update(sql))
          .isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
  }

  @Test
  void editingCatalogAndQueryDoesNotChangeOldSnapshots() {
    var submission = probes.submit("history", spec(1, SearchMode.AUTO));
    ReservedJob job = claim();
    execute.execute(job);
    var original = onlyRun(job.id());
    var old = probes.revision(revision);
    probes.addRevision(old.queryId(), "A changed question");
    catalog.save(new CatalogRepository.Model("openai", "responses-api", "test-model", false, true));
    assertThat(queries.run((UUID) original.get("id"))).isEqualTo(original);
    assertThat(probes.submit("history", spec(1, SearchMode.AUTO)).id()).isEqualTo(submission.id());
    assertThatThrownBy(() -> probes.submit("new-history", spec(1, SearchMode.AUTO)))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("inactive");
  }

  @Test
  void responseRunAndJobCompletionRollBackTogether() {
    submit(1);
    ReservedJob job = claim();
    jdbc.execute(
        "ALTER TABLE probe_runs ADD CONSTRAINT test_reject_run CHECK (outcome <> 'RESPONSE')");
    try {
      assertThatThrownBy(() -> execute.execute(job))
          .isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
      assertThat(state(job.id())).isEqualTo("RUNNING");
      assertThat(queries.runs(null, job.id(), null, 50, 0)).isEmpty();
      assertThat(
              jdbc.queryForObject(
                  "SELECT count(*) FROM probe_artifacts WHERE kind='RESPONSE'", Integer.class))
          .isZero();
      assertThat(jdbc.queryForObject("SELECT count(*) FROM execution_attempts", Integer.class))
          .isEqualTo(1);
    } finally {
      jdbc.execute("ALTER TABLE probe_runs DROP CONSTRAINT test_reject_run");
    }
    jdbc.update(
        "UPDATE probe_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=?",
        job.id());
    transactions.recover();
    assertThat(onlyRun(job.id()).get("outcome")).isEqualTo("INTERRUPTED");
  }

  @Test
  void exhaustedProfileDoesNotStarveAnotherProfileBehindOneHundredJobs() {
    submit(100);
    var second = submit(1);
    jdbc.update(
        "UPDATE probe_jobs SET credential_profile_id='another-profile' WHERE id=?",
        second.jobIds().getFirst());
    jdbc.update(
        "INSERT INTO credential_limits(profile_id,window_started_at,starts) VALUES"
            + " ('default',clock_timestamp(),10)");
    assertThat(claim().id()).isEqualTo(second.jobIds().getFirst());
  }

  @Test
  void malformedIdentifiersAndMissingCatalogFlagsIdentifyFields() {
    Browser browser = browser();
    var invalidId = get("/api/v1/jobs/not-a-uuid", String.class, browser);
    assertThat(invalidId.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);
    assertThat(json.tree(invalidId.getBody()).path("errors").get(0).path("field").asText())
        .isEqualTo("id");
    var missingFlag =
        http.exchange(
            "/api/v1/catalog/providers",
            HttpMethod.POST,
            new HttpEntity<>(Map.of("id", "other"), browser.headers()),
            String.class);
    assertThat(missingFlag.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);
    assertThat(json.tree(missingFlag.getBody()).path("errors").get(0).path("field").asText())
        .isEqualTo("active");
  }

  ProbeSpecification geminiSpec(SearchMode mode, String model) {
    catalog.save(new CatalogRepository.Model("gemini", "generate-content", model, true, true));
    return new ProbeSpecification(
        revision,
        List.of(new ExecutionTarget("gemini", "generate-content", model, "gemini")),
        1,
        new Protocol("gemini-test", "1.0", "Responda em português.", mode, 512),
        new LocaleContext("pt-BR", "BR", "America/Sao_Paulo", null, null));
  }

  @org.junit.jupiter.params.ParameterizedTest
  @org.junit.jupiter.params.provider.EnumSource(
      value = SearchMode.class,
      names = {"OFF", "AUTO"})
  void geminiHttpFlowPreservesGroundingBytesAndUsesSeparateAuthentication(SearchMode mode) {
    String response =
        """
        { "responseId":"gemini-response", "modelVersion":"gemini-reported",
          "candidates":[{"finishReason":"STOP","content":{"role":"model","parts":[{"text":"Olá 🔎"}]},
            "groundingMetadata":{"webSearchQueries":["pesquisa"],"groundingChunks":[{"web":{"uri":"https://example.org","title":"Fonte"}}]}}],
          "usageMetadata":{"promptTokenCount":10,"candidatesTokenCount":8,"totalTokenCount":18}}
        """;
    REPLY.set(new Reply(200, response, 0, Map.of(), false));
    var specification = geminiSpec(mode, "gemini-test");
    Browser browser = browser();
    HttpHeaders headers = browser.headers();
    headers.set("Idempotency-Key", "gemini-http");
    var accepted =
        http.postForEntity(
            "/api/v1/probes", new HttpEntity<>(specification, headers), String.class);
    assertThat(accepted.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
    UUID jobId = UUID.fromString(json.tree(accepted.getBody()).path("jobIds").get(0).asText());
    execute.execute(claim());
    assertThat(state(jobId)).isEqualTo("COMPLETED");
    assertThat(GOOGLE_KEY.get()).isEqualTo(SECRET);
    assertThat(GOOGLE_AUTHORIZATION.get()).isNull();
    assertThat(GOOGLE_PATH.get()).isEqualTo("/v1beta/models/gemini-test:generateContent");
    var request = json.tree(new String(REQUEST.get(), StandardCharsets.UTF_8));
    assertThat(request.path("contents").size()).isEqualTo(1);
    assertThat(request.path("contents").get(0).path("parts").get(0).path("text").asText())
        .isEqualTo(probes.revision(revision).queryText());
    assertThat(request.path("store").asBoolean(true)).isFalse();
    assertThat(request.path("generationConfig").path("maxOutputTokens").asInt()).isEqualTo(512);
    assertThat(request.path("systemInstruction").path("parts").get(0).path("text").asText())
        .isEqualTo("Responda em português.");
    assertThat(request.has("cachedContent")).isFalse();
    assertThat(request.has("tools")).isEqualTo(mode == SearchMode.AUTO);
    if (mode == SearchMode.AUTO)
      assertThat(request.path("tools").get(0).has("google_search")).isTrue();
    var runsResponse = get("/api/v1/runs?jobId=" + jobId, String.class, browser);
    assertThat(runsResponse.getStatusCode()).isEqualTo(HttpStatus.OK);
    var run = json.tree(runsResponse.getBody()).get(0);
    assertThat(run.path("record").path("provider_status").asText()).isEqualTo("STOP");
    assertThat(run.path("record").path("reported_model").asText()).isEqualTo("gemini-reported");
    assertThat(run.path("record").path("usage").path("totalTokenCount").asInt()).isEqualTo(18);
    UUID artifact = UUID.fromString(run.path("response_artifact_id").asText());
    byte[] stored =
        get("/api/v1/artifacts/" + artifact + "/body", byte[].class, browser).getBody();
    assertThat(stored).isEqualTo(response.getBytes(StandardCharsets.UTF_8));
    assertThat(queries.artifact(artifact).get("sha256")).isEqualTo(Json.sha256(stored));
    assertThat(json.write(queries.artifact(artifact))).doesNotContain(SECRET, "x-goog-api-key");
    assertThat(json.write(queries.artifacts(jobId, 50, 0))).doesNotContain(SECRET);
    catalog.save(
        new CatalogRepository.Model("gemini", "generate-content", "gemini-test", false, false));
    assertThat(queries.run(UUID.fromString(run.path("id").asText())).get("canonical_record"))
        .isEqualTo(run.path("canonical_record").asText());
  }

  @Test
  void geminiRequiredSearchAndUnsafeModelAreRejectedWithoutJobsOrNetwork() {
    var required = geminiSpec(SearchMode.REQUIRED, "gemini-test");
    assertThatThrownBy(() -> probes.submit("gemini-required", required))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("REQUIRED");
    var unsafe = geminiSpec(SearchMode.OFF, "models/escape");
    assertThatThrownBy(() -> probes.submit("gemini-unsafe", unsafe))
        .isInstanceOf(ApiException.class)
        .hasMessageContaining("without models/");
    assertThat(queries.probes(50, 0)).isEmpty();
    assertThat(queries.jobs(null, null, 50, 0)).isEmpty();
    assertThat(CALLS.get()).isZero();
  }

  @org.junit.jupiter.params.ParameterizedTest
  @org.junit.jupiter.params.provider.CsvSource({
    "200,MAX_TOKENS,PROVIDER_NOT_COMPLETED",
    "200,SAFETY,PROVIDER_NOT_COMPLETED",
    "200,INVALID,INVALID_PROVIDER_RESPONSE",
    "403,ERROR,HTTP_ERROR"
  })
  void geminiUnsuccessfulResponsesPreserveEvidence(int status, String reason, String failure) {
    String response =
        switch (reason) {
          case "INVALID" -> "{broken";
          case "ERROR" -> "{\"error\":{\"code\":403,\"status\":\"PERMISSION_DENIED\"}}";
          default -> "{\"candidates\":[{\"finishReason\":\"" + reason + "\"}]}";
        };
    REPLY.set(new Reply(status, response, 0, Map.of(), false));
    var job =
        probes
            .submit("gemini-error", geminiSpec(SearchMode.OFF, "gemini-test"))
            .jobIds()
            .getFirst();
    execute.execute(claim());
    assertThat(state(job)).isEqualTo("FAILED");
    var run = onlyRun(job);
    var record = json.tree(json.write(run.get("record")));
    assertThat(record.path("failure_code").asText()).isEqualTo(failure);
    assertThat(run.get("http_status")).isEqualTo(status);
    UUID responseId = (UUID) run.get("response_artifact_id");
    assertThat(queries.body(responseId).body())
        .isEqualTo(response.getBytes(StandardCharsets.UTF_8));
    assertThat(CALLS.get()).isEqualTo(1);
  }
}
