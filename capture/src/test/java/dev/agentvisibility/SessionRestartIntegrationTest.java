package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.CookieManager;
import java.net.CookiePolicy;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import org.junit.jupiter.api.Test;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.web.context.WebServerApplicationContext;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

@Testcontainers
class SessionRestartIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  @Test
  void authenticatedSessionSurvivesApplicationRestart() throws Exception {
    CookieManager cookies = new CookieManager(null, CookiePolicy.ACCEPT_ALL);
    HttpClient client =
        HttpClient.newBuilder()
            .cookieHandler(cookies)
            .connectTimeout(Duration.ofSeconds(5))
            .build();
    ObjectMapper json = new ObjectMapper();

    try (ConfigurableApplicationContext first = application()) {
      URI base = base(first);
      HttpResponse<String> csrf =
          client.send(
              HttpRequest.newBuilder(base.resolve("/api/v1/auth/csrf")).GET().build(),
              HttpResponse.BodyHandlers.ofString());
      String token = json.readTree(csrf.body()).path("token").asText();
      HttpResponse<String> registration =
          client.send(
              HttpRequest.newBuilder(base.resolve("/api/v1/auth/register"))
                  .header("Content-Type", "application/json")
                  .header("X-XSRF-TOKEN", token)
                  .POST(
                      HttpRequest.BodyPublishers.ofString(
                          """
                          {
                            "email": "restart@example.test",
                            "password": "correct-horse-battery-staple",
                            "displayName": "Restart Test",
                            "organizationName": "Restart Organization"
                          }
                          """))
                  .build(),
              HttpResponse.BodyHandlers.ofString());
      assertThat(registration.statusCode()).isEqualTo(201);
      assertThat(first.getBean(JdbcTemplate.class).queryForObject(
              "SELECT count(*) FROM app.spring_session", Integer.class))
          .isEqualTo(1);
    }

    try (ConfigurableApplicationContext second = application()) {
      HttpResponse<String> profile =
          client.send(
              HttpRequest.newBuilder(base(second).resolve("/api/v1/auth/me")).GET().build(),
              HttpResponse.BodyHandlers.ofString());
      assertThat(profile.statusCode()).isEqualTo(200);
      assertThat(json.readTree(profile.body()).path("email").asText())
          .isEqualTo("restart@example.test");
    }
  }

  private ConfigurableApplicationContext application() {
    String previousServerPort = System.getProperty("server.port");
    System.setProperty("server.port", "0");
    try {
      return new SpringApplicationBuilder(CaptureApplication.class)
          .run(
              "--server.address=127.0.0.1",
              "--server.port=0",
              "--spring.profiles.active=test",
              "--spring.datasource.url=" + POSTGRES.getJdbcUrl(),
              "--spring.datasource.username=" + POSTGRES.getUsername(),
              "--spring.datasource.password=" + POSTGRES.getPassword(),
              "--capture.worker-enabled=false",
              "--logging.level.root=WARN");
    } finally {
      if (previousServerPort == null) {
        System.clearProperty("server.port");
      } else {
        System.setProperty("server.port", previousServerPort);
      }
    }
  }

  private URI base(ConfigurableApplicationContext application) {
    int port = ((WebServerApplicationContext) application).getWebServer().getPort();
    return URI.create("http://127.0.0.1:" + port);
  }
}
