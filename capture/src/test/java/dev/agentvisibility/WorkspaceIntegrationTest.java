package dev.agentvisibility;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import dev.agentvisibility.provider.application.CatalogRepository;
import dev.agentvisibility.provider.application.ProviderCapabilityRepository;
import dev.agentvisibility.provider.application.ProviderCapabilityRepository.LiveValidationStatus;
import jakarta.servlet.http.Cookie;
import java.util.UUID;
import java.time.Instant;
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
class WorkspaceIntegrationTest {
  @Container
  static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:17.11");

  private static final String PASSWORD = "correct-horse-battery-staple";

  @DynamicPropertySource
  static void properties(DynamicPropertyRegistry registry) {
    registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
    registry.add("spring.datasource.username", POSTGRES::getUsername);
    registry.add("spring.datasource.password", POSTGRES::getPassword);
    registry.add("capture.credentials.gemini", () -> "integration-secret");
  }

  @Autowired MockMvc http;
  @Autowired JdbcTemplate jdbc;
  @Autowired ObjectMapper json;
  @Autowired CatalogRepository catalog;
  @Autowired ProviderCapabilityRepository capabilities;

  @BeforeEach
  void clearApplicationState() {
    jdbc.execute("TRUNCATE app.users CASCADE");
  }

  @Test
  void ownerConfiguresACompleteWorkspaceFromTheProductApi() throws Exception {
    Session owner = register("owner@example.test", "Workspace Owner", "Owner Organization");
    JsonNode workspace =
        mutate(
            post("/api/v1/workspaces"),
            owner,
            """
            {"organizationId":"%s","name":"Visibility BR","slug":"visibility-br"}
            """
                .formatted(owner.organizationId()),
            201);
    String workspaceId = workspace.get("id").asText();

    http.perform(get("/api/v1/workspaces").cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[0].id").value(workspaceId));
    http.perform(get("/api/v1/workspaces/{id}", workspaceId).cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.slug").value("visibility-br"));

    JsonNode owned =
        mutate(
            post("/api/v1/workspaces/{id}/entities", workspaceId),
            owner,
            "{\"canonicalName\":\"ALLEAD\",\"role\":\"OWNED\"}",
            201);
    String ownedId = owned.get("id").asText();
    mutate(
        post("/api/v1/workspaces/{id}/entities/{entityId}/aliases", workspaceId, ownedId),
        owner,
        "{\"alias\":\"Allead Engine\"}",
        201);
    mutate(
        post("/api/v1/workspaces/{id}/entities/{entityId}/domains", workspaceId, ownedId),
        owner,
        "{\"domain\":\"alléad.example\"}",
        201);

    JsonNode competitor =
        mutate(
            post("/api/v1/workspaces/{id}/entities", workspaceId),
            owner,
            "{\"canonicalName\":\"Competitor\",\"role\":\"COMPETITOR\"}",
            201);
    assertThat(competitor.get("role").asText()).isEqualTo("COMPETITOR");

    JsonNode query =
        mutate(
            post("/api/v1/workspaces/{id}/queries", workspaceId),
            owner,
            "{\"queryText\":\"Qual plataforma oferece melhor inteligência comercial?\","
                + "\"label\":\"Descoberta\"}",
            201);
    assertThat(query.get("revision").asInt()).isEqualTo(1);
    assertThat(jdbc.queryForObject("SELECT count(*) FROM public.queries", Integer.class))
        .isEqualTo(1);
    assertThat(jdbc.queryForObject("SELECT count(*) FROM public.query_revisions", Integer.class))
        .isEqualTo(1);

    catalog.save(
        new CatalogRepository.Model(
            "gemini", "generate-content", "workspace-model", true, true));
    enableGemini("workspace-model");
    http.perform(
            get("/api/v1/workspaces/{id}/available-targets", workspaceId)
                .cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[0].provider").value("gemini"))
        .andExpect(jsonPath("$[0].model").value("workspace-model"))
        .andExpect(jsonPath("$[0].operational").value(true));
    JsonNode targets =
        mutate(
            put("/api/v1/workspaces/{id}/targets", workspaceId),
            owner,
            """
            {"targets":[{"provider":"gemini","surface":"generate-content",
              "model":"workspace-model","credentialProfileId":"gemini",
              "options":{"temperature":0.2}}]}
            """,
            200);
    assertThat(targets.get(0).path("options").path("temperature").asDouble()).isEqualTo(0.2);

    JsonNode protocol =
        mutate(
            post("/api/v1/workspaces/{id}/protocol-variants", workspaceId),
            owner,
            """
            {"protocolKey":"organic","version":"1.0","instructions":"Responda objetivamente.",
             "webSearch":"AUTO","maxOutputTokens":512}
            """,
            201);
    assertThat(protocol.get("webSearch").asText()).isEqualTo("AUTO");

    http.perform(get("/api/v1/workspaces/{id}/entities", workspaceId).cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[0].aliases[0]").value("Allead Engine"))
        .andExpect(jsonPath("$[0].domains[0]").value("alléad.example"));
    http.perform(get("/api/v1/workspaces/{id}/queries", workspaceId).cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[0].queryText").value(query.get("queryText").asText()));
    http.perform(get("/api/v1/workspaces/{id}/targets", workspaceId).cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[0].model").value("workspace-model"));
    http.perform(
            get("/api/v1/workspaces/{id}/protocol-variants", workspaceId)
                .cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[0].protocolKey").value("organic"));
  }

  @Test
  void memberCanReadButCannotMutateAndOutsiderCannotDiscoverWorkspace() throws Exception {
    Session owner = register("owner-isolation@example.test", "Owner", "Tenant A");
    Session member = register("member@example.test", "Member", "Tenant Member");
    Session outsider = register("outsider@example.test", "Outsider", "Tenant B");
    JsonNode workspace =
        mutate(
            post("/api/v1/workspaces"),
            owner,
            "{\"organizationId\":\"%s\",\"name\":\"Private Workspace\"}"
                .formatted(owner.organizationId()),
            201);
    UUID workspaceId = UUID.fromString(workspace.get("id").asText());
    jdbc.update(
        """
        INSERT INTO app.organization_memberships (organization_id, user_id, role)
        VALUES (?, ?, 'MEMBER')
        """,
        owner.organizationId(),
        member.userId());

    http.perform(get("/api/v1/workspaces/{id}", workspaceId).cookie(member.session()))
        .andExpect(status().isOk());
    mutate(
        patch("/api/v1/workspaces/{id}", workspaceId),
        member,
        "{\"name\":\"Forbidden Rename\"}",
        403);

    http.perform(get("/api/v1/workspaces/{id}", workspaceId).cookie(outsider.session()))
        .andExpect(status().isNotFound());
    mutate(
        post("/api/v1/workspaces/{id}/entities", workspaceId),
        outsider,
        "{\"canonicalName\":\"Cross tenant\",\"role\":\"OWNED\"}",
        404);
    assertThat(
            jdbc.queryForObject(
                "SELECT name FROM app.workspaces WHERE id = ?", String.class, workspaceId))
        .isEqualTo("Private Workspace");
  }

  @Test
  void uniquenessAndProviderCapabilityViolationsFailBeforeCorruptingConfiguration()
      throws Exception {
    Session owner = register("validation@example.test", "Owner", "Validation Org");
    String workspaceId =
        mutate(
                post("/api/v1/workspaces"),
                owner,
                "{\"organizationId\":\"%s\",\"name\":\"Validation\"}"
                    .formatted(owner.organizationId()),
                201)
            .get("id")
            .asText();
    String firstEntity =
        mutate(
                post("/api/v1/workspaces/{id}/entities", workspaceId),
                owner,
                "{\"canonicalName\":\"First\",\"role\":\"OWNED\"}",
                201)
            .get("id")
            .asText();
    String secondEntity =
        mutate(
                post("/api/v1/workspaces/{id}/entities", workspaceId),
                owner,
                "{\"canonicalName\":\"Second\",\"role\":\"COMPETITOR\"}",
                201)
            .get("id")
            .asText();

    mutate(
        post("/api/v1/workspaces/{id}/entities/{entityId}/aliases", workspaceId, firstEntity),
        owner,
        "{\"alias\":\"Shared Name\"}",
        201);
    mutate(
        post("/api/v1/workspaces/{id}/entities/{entityId}/aliases", workspaceId, secondEntity),
        owner,
        "{\"alias\":\"shared name\"}",
        409);

    catalog.save(
        new CatalogRepository.Model(
            "gemini", "generate-content", "unvalidated-workspace-model", true, true));
    http.perform(
            get("/api/v1/workspaces/{id}/available-targets", workspaceId)
                .cookie(owner.session()))
        .andExpect(status().isOk())
        .andExpect(
            jsonPath("$[?(@.model == 'unvalidated-workspace-model')]").isEmpty());
    mutate(
        put("/api/v1/workspaces/{id}/targets", workspaceId),
        owner,
        """
        {"targets":[{"provider":"gemini","surface":"generate-content",
          "model":"unvalidated-workspace-model","credentialProfileId":"gemini"}]}
        """,
        400);

    catalog.save(
        new CatalogRepository.Model(
            "gemini", "generate-content", "inactive-workspace-model", false, true));
    enableGemini("inactive-workspace-model");
    mutate(
        put("/api/v1/workspaces/{id}/targets", workspaceId),
        owner,
        """
        {"targets":[{"provider":"gemini","surface":"generate-content",
          "model":"inactive-workspace-model","credentialProfileId":"gemini"}]}
        """,
        400);
    assertThat(
            jdbc.queryForObject(
                "SELECT count(*) FROM app.workspace_targets WHERE workspace_id = ?",
                Integer.class,
                UUID.fromString(workspaceId)))
        .isZero();
  }

  private void enableGemini(String model) {
    capabilities.save(
        new ProviderCapabilityRepository.Validation(
            "gemini",
            "generate-content",
            model,
            "gemini",
            true,
            LiveValidationStatus.PASSED,
            "gemini-generate-content",
            "1.0.0",
            "1.0",
            Instant.parse("2026-09-11T12:00:00Z"),
            "integration-test"));
  }

  private Session register(String email, String displayName, String organizationName)
      throws Exception {
    Csrf csrf = csrf(null);
    MvcResult result =
        http.perform(
                post("/api/v1/auth/register")
                    .cookie(csrf.cookie())
                    .header(csrf.headerName(), csrf.token())
                    .contentType(MediaType.APPLICATION_JSON)
                    .content(
                        """
                        {"email":"%s","password":"%s","displayName":"%s",
                         "organizationName":"%s"}
                        """
                            .formatted(email, PASSWORD, displayName, organizationName)))
            .andExpect(status().isCreated())
            .andReturn();
    JsonNode body = json.readTree(result.getResponse().getContentAsByteArray());
    return new Session(
        UUID.fromString(body.get("userId").asText()),
        UUID.fromString(body.path("memberships").get(0).get("organizationId").asText()),
        result.getResponse().getCookie("ALLEAD_SESSION"));
  }

  private JsonNode mutate(
      org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder request,
      Session session,
      String body,
      int expectedStatus)
      throws Exception {
    Csrf csrf = csrf(session.session());
    MvcResult result =
        http.perform(
                request
                    .cookie(session.session(), csrf.cookie())
                    .header(csrf.headerName(), csrf.token())
                    .contentType(MediaType.APPLICATION_JSON)
                    .content(body))
            .andExpect(status().is(expectedStatus))
            .andReturn();
    byte[] content = result.getResponse().getContentAsByteArray();
    return content.length == 0 ? json.createObjectNode() : json.readTree(content);
  }

  private Csrf csrf(Cookie session) throws Exception {
    var request = get("/api/v1/auth/csrf");
    if (session != null) {
      request.cookie(session);
    }
    MvcResult result = http.perform(request).andExpect(status().isOk()).andReturn();
    JsonNode body = json.readTree(result.getResponse().getContentAsByteArray());
    return new Csrf(
        body.get("token").asText(),
        body.get("headerName").asText(),
        result.getResponse().getCookie("XSRF-TOKEN"));
  }

  private record Csrf(String token, String headerName, Cookie cookie) {}

  private record Session(UUID userId, UUID organizationId, Cookie session) {}
}
