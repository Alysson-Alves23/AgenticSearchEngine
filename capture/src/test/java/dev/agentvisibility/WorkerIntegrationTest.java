package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;
import static org.awaitility.Awaitility.await;

import com.sun.net.httpserver.HttpServer;
import dev.agentvisibility.evidence.application.CaptureQueries;
import dev.agentvisibility.probe.application.ProbeService;
import dev.agentvisibility.probe.domain.ProbeSpecification;
import dev.agentvisibility.probe.domain.ProbeSpecification.*;
import dev.agentvisibility.provider.application.*;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.Executors;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.*;
import org.springframework.test.annotation.DirtiesContext;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.*;

@Testcontainers
@ActiveProfiles("test")
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
@SpringBootTest(
    properties = {
      "capture.worker-enabled=true",
      "capture.poll-ms=100",
      "capture.heartbeat-ms=500",
      "capture.lease-seconds=10",
      "capture.timeout-seconds=20"
    })
class WorkerIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  private static final HttpServer STUB = startServer();

  private static HttpServer startServer() {
    try {
      var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
      server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
      server.createContext(
          "/v1/responses",
          exchange -> {
            exchange.getRequestBody().readAllBytes();
            try {
              Thread.sleep(
                  12_000); // Deliberately exceeds the original lease; heartbeat must renew it.
              byte[] body =
                  "{\"id\":\"worker-test\",\"status\":\"completed\",\"output\":[]}"
                      .getBytes(StandardCharsets.UTF_8);
              exchange.getResponseHeaders().set("Content-Type", "application/json");
              exchange.sendResponseHeaders(200, body.length);
              exchange.getResponseBody().write(body);
            } catch (InterruptedException e) {
              Thread.currentThread().interrupt();
            } finally {
              exchange.close();
            }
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
    registry.add("capture.credentials.default", () -> "worker-fake-key");
    registry.add(
        "capture.openai-endpoint",
        () -> "http://127.0.0.1:" + STUB.getAddress().getPort() + "/v1/responses");
  }

  @Autowired ProbeService probes;
  @Autowired CatalogService catalog;
  @Autowired CaptureQueries queries;

  @Test
  void scheduledWorkerCompletesJobWithHeartbeatsAndNoManualExecution() {
    catalog.save(
        new CatalogRepository.Model("openai", "responses-api", "worker-model", true, false));
    var revision = probes.createQuery("Worker integration test");
    var submission =
        probes.submit(
            "worker-e2e",
            new ProbeSpecification(
                revision.id(),
                List.of(new ExecutionTarget("openai", "responses-api", "worker-model", "default")),
                1,
                new Protocol("worker-test", "1.0", null, SearchMode.OFF, 128),
                new LocaleContext("pt-BR", "BR", "America/Sao_Paulo", null, null)));
    var jobId = submission.jobIds().getFirst();
    await()
        .atMost(Duration.ofSeconds(25))
        .untilAsserted(() -> assertThat(queries.job(jobId).get("state")).isEqualTo("COMPLETED"));
    var runs = queries.runs(null, jobId, null, 50, 0);
    assertThat(runs).hasSize(1);
    assertThat(runs.getFirst().get("outcome")).isEqualTo("RESPONSE");
  }

  @AfterAll
  static void stop() {
    STUB.stop(0);
  }
}
