package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

@Testcontainers
@ActiveProfiles("test")
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
@SpringBootTest(properties = "app.security.legacy-capture-endpoints-enabled=false")
@AutoConfigureMockMvc
class AuthenticationIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  private static final String PASSWORD = "correct-horse-battery-staple";

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) {
    registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
    registry.add("spring.datasource.username", POSTGRES::getUsername);
    registry.add("spring.datasource.password", POSTGRES::getPassword);
  }

  @Autowired MockMvc http;
  @Autowired JdbcTemplate jdbc;
  @Autowired ObjectMapper json;

  @BeforeEach
  void clearIdentityState() {
    jdbc.execute("TRUNCATE app.users CASCADE");
    jdbc.execute("TRUNCATE app.spring_session CASCADE");
  }

  @Test
  void registerCreatesOwnerWithHashedPasswordAndPersistentSession() throws Exception {
    MvcResult registration = register("Owner@Example.test", PASSWORD);
    Cookie session = registration.getResponse().getCookie("ALLEAD_SESSION");

    assertThat(session).isNotNull();
    assertThat(session.isHttpOnly()).isTrue();
    assertThat(session.getPath()).isEqualTo("/");
    assertThat(session.getAttribute("SameSite")).isEqualTo("Lax");
    assertThat(registration.getResponse().getContentAsString())
        .doesNotContain(PASSWORD, "passwordHash");
    assertThat(
            jdbc.queryForObject(
                "SELECT password_hash FROM app.users WHERE normalized_email = ?",
                String.class,
                "owner@example.test"))
        .startsWith("$2")
        .isNotEqualTo(PASSWORD);
    assertThat(
            jdbc.queryForObject(
                "SELECT role FROM app.organization_memberships", String.class))
        .isEqualTo("OWNER");
    assertThat(jdbc.queryForObject("SELECT count(*) FROM app.spring_session", Integer.class))
        .isEqualTo(1);

    http.perform(get("/api/v1/auth/me").cookie(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.email").value("Owner@Example.test"))
        .andExpect(jsonPath("$.memberships[0].role").value("OWNER"));
  }

  @Test
  void csrfIsRequiredAndLogoutInvalidatesTheSession() throws Exception {
    http.perform(
            post("/api/v1/auth/register")
                .contentType(MediaType.APPLICATION_JSON)
                .content(registrationBody("csrf@example.test", PASSWORD)))
        .andExpect(status().isForbidden());
    assertThat(jdbc.queryForObject("SELECT count(*) FROM app.users", Integer.class)).isZero();

    Cookie session = register("csrf@example.test", PASSWORD).getResponse().getCookie("ALLEAD_SESSION");
    Csrf csrf = csrf(session);
    http.perform(
            post("/api/v1/auth/logout")
                .cookie(session, csrf.cookie())
                .header(csrf.headerName(), csrf.token()))
        .andExpect(status().isNoContent())
        .andExpect(cookie().maxAge("ALLEAD_SESSION", 0));

    http.perform(get("/api/v1/auth/me").cookie(session)).andExpect(status().isUnauthorized());
  }

  @Test
  void loginRejectsWrongCredentialsWithoutLeakingWhichFieldFailed() throws Exception {
    register("login@example.test", PASSWORD);
    Csrf csrf = csrf(null);

    http.perform(
            post("/api/v1/auth/login")
                .cookie(csrf.cookie())
                .header(csrf.headerName(), csrf.token())
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"login@example.test\",\"password\":\"wrong-password\"}"))
        .andExpect(status().isUnauthorized())
        .andExpect(jsonPath("$.detail").value("Invalid email or password"));

    http.perform(get("/api/v1/auth/me")).andExpect(status().isUnauthorized());
  }

  @Test
  void requestCorrelationIsReturnedAndInvalidInputIsReplaced() throws Exception {
    http.perform(get("/api/v1/auth/csrf").header("X-Request-ID", "smoke-request-71"))
        .andExpect(status().isOk())
        .andExpect(header().string("X-Request-ID", "smoke-request-71"));

    http.perform(get("/api/v1/auth/csrf").header("X-Request-ID", "bad value"))
        .andExpect(status().isOk())
        .andExpect(
            header()
                .string(
                    "X-Request-ID",
                    org.hamcrest.Matchers.matchesPattern("[a-f0-9-]{36}")));
  }

  @Test
  void duplicateNormalizedEmailIsAConflict() throws Exception {
    register("duplicate@example.test", PASSWORD);
    Csrf csrf = csrf(null);
    http.perform(
            post("/api/v1/auth/register")
                .cookie(csrf.cookie())
                .header(csrf.headerName(), csrf.token())
                .contentType(MediaType.APPLICATION_JSON)
                .content(registrationBody("DUPLICATE@example.test", PASSWORD)))
        .andExpect(status().isConflict());
    assertThat(jdbc.queryForObject("SELECT count(*) FROM app.users", Integer.class)).isEqualTo(1);
  }

  @Test
  void authenticatedTenantCannotUseUnscopedLegacyCaptureEndpoints() throws Exception {
    Cookie session = register("tenant@example.test", PASSWORD).getResponse().getCookie("ALLEAD_SESSION");
    http.perform(get("/api/v1/runs").cookie(session)).andExpect(status().isForbidden());
  }

  private MvcResult register(String email, String password) throws Exception {
    Csrf csrf = csrf(null);
    return http.perform(
            post("/api/v1/auth/register")
                .cookie(csrf.cookie())
                .header(csrf.headerName(), csrf.token())
                .contentType(MediaType.APPLICATION_JSON)
                .content(registrationBody(email, password)))
        .andExpect(status().isCreated())
        .andExpect(jsonPath("$.userId").isNotEmpty())
        .andExpect(jsonPath("$.memberships[0].role").value("OWNER"))
        .andReturn();
  }

  private Csrf csrf(Cookie session) throws Exception {
    var request = get("/api/v1/auth/csrf");
    if (session != null) {
      request.cookie(session);
    }
    MvcResult result = http.perform(request).andExpect(status().isOk()).andReturn();
    JsonNode body = json.readTree(result.getResponse().getContentAsByteArray());
    Cookie cookie = result.getResponse().getCookie("XSRF-TOKEN");
    assertThat(cookie).isNotNull();
    return new Csrf(body.get("token").asText(), body.get("headerName").asText(), cookie);
  }

  private static String registrationBody(String email, String password) {
    return """
        {
          "email": "%s",
          "password": "%s",
          "displayName": "Test Owner",
          "organizationName": "Test Organization"
        }
        """
        .formatted(email, password);
  }

  private record Csrf(String token, String headerName, Cookie cookie) {}
}
