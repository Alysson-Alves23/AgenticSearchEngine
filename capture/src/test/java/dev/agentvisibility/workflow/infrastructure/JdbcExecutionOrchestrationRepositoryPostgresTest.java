package dev.agentvisibility.workflow.infrastructure;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchDetail;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchItem;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisBatchSummary;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisJobState;
import dev.agentvisibility.analysis.application.AnalysisClient.AnalysisProfile;
import dev.agentvisibility.probe.application.ProbeRepository.Submission;
import java.time.Instant;
import java.time.Duration;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.aop.framework.ProxyFactory;
import org.springframework.transaction.interceptor.TransactionInterceptor;
import org.springframework.transaction.annotation.AnnotationTransactionAttributeSource;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

class JdbcExecutionOrchestrationRepositoryPostgresTest {
  private static final String HASH = "a".repeat(64);
  private JdbcTemplate jdbc;
  private JdbcExecutionOrchestrationRepository repository;

  @BeforeEach
  void connect() {
    String databaseUrl = System.getenv("APPLICATION_TEST_DATABASE_URL");
    Assumptions.assumeTrue(
        databaseUrl != null && !databaseUrl.isBlank(),
        "APPLICATION_TEST_DATABASE_URL is not configured");
    jdbc = new JdbcTemplate(new DriverManagerDataSource(databaseUrl));
    var target = new JdbcExecutionOrchestrationRepository(jdbc);
    var proxy = new ProxyFactory(target);
    proxy.setProxyTargetClass(true);
    proxy.addAdvice(new TransactionInterceptor(new DataSourceTransactionManager(jdbc.getDataSource()),
        new AnnotationTransactionAttributeSource()));
    repository = (JdbcExecutionOrchestrationRepository) proxy.getProxy();
  }

  @Test
  void reconcilesRetriesIntoOneSelectedRunAndProjectsAnalysisProgress() {
    Fixture fixture = fixture();
    Submission submission =
        new Submission(fixture.requestId(), HASH, List.of(fixture.jobId()));

    repository.attachCapture(fixture.executionId(), fixture.claimToken(), fixture.itemId(), submission);
    var queued = repository.refreshCapture(fixture.executionId(), fixture.claimToken());
    assertThat(queued.queued()).isEqualTo(1);
    assertThat(queued.selectedRunIds()).isEmpty();

    UUID failedRun = captureRun(fixture, 1, "NETWORK_ERROR");
    captureRun(fixture, 2, "NETWORK_ERROR");
    UUID successfulRun = captureRun(fixture, 3, "RESPONSE");
    jdbc.update(
        "UPDATE public.probe_jobs SET state = 'COMPLETED', attempt_number = 3 WHERE id = ?",
        fixture.jobId());

    var captured = repository.refreshCapture(fixture.executionId(), fixture.claimToken());
    assertThat(captured.readyForAnalysis(1)).isTrue();
    assertThat(captured.succeeded()).isEqualTo(1);
    assertThat(captured.selectedRunIds()).containsExactly(successfulRun).doesNotContain(failedRun);
    assertThat(
            jdbc.queryForObject(
                "SELECT selected_run_id FROM app.execution_items WHERE id = ?",
                UUID.class,
                fixture.itemId()))
        .isEqualTo(successfulRun);

    UUID batchId = UUID.randomUUID();
    String externalId = "execution:" + fixture.executionId() + ":analysis-v1";
    repository.bindAnalysisBatch(
        fixture.executionId(), fixture.claimToken(),
        new AnalysisBatchSummary(
            batchId,
            externalId,
            AnalysisJobState.PENDING,
            1,
            0,
            0,
            Instant.now(),
            null,
            null));
    UUID consolidatedId = UUID.randomUUID();
    AnalysisBatchItem item =
        new AnalysisBatchItem(
            UUID.randomUUID(),
            successfulRun,
            AnalysisJobState.SUCCEEDED,
            1,
            3,
            Instant.now(),
            null,
            null,
            consolidatedId,
            Instant.now(),
            Instant.now(),
            Instant.now());
    repository.applyAnalysisBatch(
        fixture.executionId(), fixture.claimToken(),
        new AnalysisBatchDetail(
            batchId,
            externalId,
            AnalysisJobState.SUCCEEDED,
            1,
            1,
            0,
            Instant.now(),
            Instant.now(),
            Instant.now(),
            fixture.contextId(),
            "b".repeat(64),
            new AnalysisProfile(
                "analysis-profile/1.0",
                List.of(
                    "citation_attribution",
                    "entity_mention",
                    "perception",
                    "ranking",
                    "recommendation")),
            "c".repeat(64),
            List.of(item)));

    assertThat(
            jdbc.queryForMap(
                """
                SELECT status, capture_succeeded, capture_failed,
                       analysis_pending, analysis_running,
                       analysis_succeeded, analysis_failed
                FROM app.executions WHERE id = ?
                """,
                fixture.executionId()))
        .containsEntry("status", "FINALIZING")
        .containsEntry("capture_succeeded", 1)
        .containsEntry("capture_failed", 0)
        .containsEntry("analysis_pending", 0)
        .containsEntry("analysis_running", 0)
        .containsEntry("analysis_succeeded", 1)
        .containsEntry("analysis_failed", 0);
    assertThat(
            jdbc.queryForMap(
                """
                SELECT status, analysis_state, consolidated_analysis_id
                FROM app.execution_items WHERE id = ?
                """,
                fixture.itemId()))
        .containsEntry("status", "COMPLETED")
        .containsEntry("analysis_state", "COMPLETED")
        .containsEntry("consolidated_analysis_id", consolidatedId);
    var finalItem = repository.finalizationItems(fixture.executionId(), fixture.claimToken()).getFirst();
    var scopes = List.of(
        new dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.MetricScopeKey("OVERALL", null, null),
        new dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.MetricScopeKey("TARGET", finalItem.targetId(), null),
        new dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.MetricScopeKey("PROTOCOL_VARIANT", null, finalItem.protocolVariantId()),
        new dev.agentvisibility.workflow.application.ExecutionOrchestrationRepository.MetricScopeKey("TARGET_PROTOCOL_VARIANT", finalItem.targetId(), finalItem.protocolVariantId()));
    assertThatThrownBy(() -> repository.finish(fixture.executionId(), fixture.claimToken(), scopes))
        .hasMessageContaining("Mandatory execution metric scopes are missing");
    for (var scope : scopes) {
      var snapshotId = UUID.randomUUID();
      repository.publishScope(fixture.executionId(), fixture.claimToken(), scope, snapshotId);
      repository.publishScope(fixture.executionId(), fixture.claimToken(), scope, snapshotId);
      assertThatThrownBy(() -> repository.publishScope(fixture.executionId(), fixture.claimToken(), scope, UUID.randomUUID()))
          .hasMessageContaining("Published scope is immutable");
    }
    assertThat(repository.publishedScopes(fixture.executionId(), fixture.claimToken())).hasSize(4);
    repository.finish(fixture.executionId(), fixture.claimToken(), scopes);
    assertThat(jdbc.queryForObject("SELECT status FROM app.executions WHERE id = ?", String.class, fixture.executionId()))
        .isEqualTo("COMPLETED");
    assertThatThrownBy(
            () ->
                jdbc.update(
                    "UPDATE app.executions SET analysis_batch_id = ? WHERE id = ?",
                    UUID.randomUUID(),
                    fixture.executionId()))
        .hasMessageContaining("Execution configuration is immutable");
    assertThatThrownBy(
            () ->
                jdbc.update(
                    "UPDATE app.execution_items SET selected_run_id = ? WHERE id = ?",
                    failedRun,
                    fixture.itemId()))
        .hasMessageContaining("Execution item identity is immutable");
  }

  @Test
  void allRetriesFailedKeepTheTerminalObservationAuditableButDoNotSelectItForAnalysis() {
    var fixture = fixture();
    repository.attachCapture(fixture.executionId(), fixture.claimToken(), fixture.itemId(),
        new Submission(fixture.requestId(), HASH, List.of(fixture.jobId())));
    captureRun(fixture, 1, "NETWORK_ERROR");
    captureRun(fixture, 2, "NETWORK_ERROR");
    var terminal = captureRun(fixture, 3, "NETWORK_ERROR");
    jdbc.update("UPDATE public.probe_jobs SET state = 'FAILED', attempt_number = 3 WHERE id = ?",
        fixture.jobId());
    var progress = repository.refreshCapture(fixture.executionId(), fixture.claimToken());
    assertThat(progress.selectedRunIds()).isEmpty();
    assertThat(progress.failed()).isEqualTo(1);
    assertThat(progress.terminalWithoutRun()).isEqualTo(1);
    assertThat(repository.refreshCapture(fixture.executionId(), fixture.claimToken()).selectedRunIds())
        .isEmpty();
    assertThat(
            jdbc.queryForMap(
                "SELECT status, analysis_state, capture_run_id, selected_run_id, failure "
                    + "FROM app.execution_items WHERE id = ?",
                fixture.itemId()))
        .containsEntry("status", "FAILED")
        .containsEntry("analysis_state", "FAILED")
        .containsEntry("capture_run_id", terminal)
        .containsEntry("selected_run_id", null)
        .extractingByKey("failure")
        .asString()
        .contains("CAPTURE_FAILED");
  }

  @Test
  void expiredClaimCannotPersistOrReleaseReplacementClaim() {
    var fixture = fixture();
    var replacement = UUID.randomUUID();
    jdbc.update("UPDATE app.executions SET orchestration_claim_token = ? WHERE id = ?",
        replacement, fixture.executionId());
    assertThatThrownBy(() -> repository.fail(fixture.executionId(), fixture.claimToken(), "STALE"))
        .hasMessageContaining("claim expired or replaced");
    repository.release(fixture.executionId(), fixture.claimToken());
    assertThat(jdbc.queryForObject("SELECT orchestration_claim_token FROM app.executions WHERE id = ?",
        UUID.class, fixture.executionId())).isEqualTo(replacement);
  }

  @Test
  void capturePollingDoesNotResetSubmissionRetryBudget() {
    var fixture = fixture();
    repository.defer(fixture.executionId(), fixture.claimToken(), "ANALYSIS_TIMEOUT", Duration.ofSeconds(1));
    repository.refreshCapture(fixture.executionId(), fixture.claimToken());
    assertThat(jdbc.queryForObject("SELECT orchestration_attempts FROM app.executions WHERE id = ?",
        Integer.class, fixture.executionId())).isEqualTo(1);
  }

  @Test
  void twoInstancesClaimOnceAndRestartRecoversExpiredLease() throws Exception {
    var fixture = fixture();
    jdbc.update("UPDATE app.executions SET orchestration_claim_token = NULL, "
        + "orchestration_claim_expires_at = NULL, orchestration_available_at = '1970-01-01' WHERE id = ?",
        fixture.executionId());
    var other = new JdbcExecutionOrchestrationRepository(jdbc);
    try (var workers = java.util.concurrent.Executors.newFixedThreadPool(2)) {
      var start = new java.util.concurrent.CountDownLatch(1);
      var first = workers.submit(() -> { start.await(); return repository.nextReady(Duration.ofMinutes(2)); });
      var second = workers.submit(() -> { start.await(); return other.nextReady(Duration.ofMinutes(2)); });
      start.countDown();
      var claims = java.util.stream.Stream.of(first.get(), second.get())
          .flatMap(java.util.Optional::stream).toList();
      assertThat(claims.stream().filter(c -> c.id().equals(fixture.executionId())).count()).isEqualTo(1);
      var original = claims.stream().filter(c -> c.id().equals(fixture.executionId())).findFirst().orElseThrow();
      jdbc.update("UPDATE app.executions SET orchestration_claim_expires_at = clock_timestamp() - interval '1 second' WHERE id = ?",
          fixture.executionId());
      var recovered = other.nextReady(Duration.ofMinutes(2)).orElseThrow();
      assertThat(recovered.id()).isEqualTo(fixture.executionId());
      assertThat(recovered.claimToken()).isNotEqualTo(original.claimToken());
      assertThatThrownBy(() -> repository.fail(original.id(), original.claimToken(), "STALE"))
          .hasMessageContaining("claim expired or replaced");
      repository.release(recovered.id(), recovered.claimToken());
      for (var claim : claims) repository.release(claim.id(), claim.claimToken());
    } finally {
      jdbc.update("UPDATE app.executions SET orchestration_available_at = clock_timestamp() + interval '1 day' WHERE id = ?",
          fixture.executionId());
    }
  }

  private Fixture fixture() {
    UUID userId = UUID.randomUUID();
    UUID organizationId = UUID.randomUUID();
    UUID workspaceId = UUID.randomUUID();
    UUID queryId = UUID.randomUUID();
    UUID queryRevisionId = UUID.randomUUID();
    UUID workspaceQueryId = UUID.randomUUID();
    UUID targetId = UUID.randomUUID();
    UUID protocolId = UUID.randomUUID();
    UUID executionId = UUID.randomUUID();
    UUID itemId = UUID.randomUUID();
    UUID requestId = UUID.randomUUID();
    UUID jobId = UUID.randomUUID();
    UUID contextId = UUID.randomUUID();
    String suffix = executionId.toString();

    jdbc.update(
        "INSERT INTO public.models(provider_id, surface_id, id, web_search_supported)"
            + " VALUES ('gemini', 'generate-content', ?, true) ON CONFLICT DO NOTHING",
        "orchestration-model");
    jdbc.update("INSERT INTO public.queries(id) VALUES (?)", queryId);
    jdbc.update(
        "INSERT INTO public.query_revisions(id, query_id, revision, query_text) VALUES (?, ?, 1, 'query')",
        queryRevisionId,
        queryId);
    jdbc.update(
        "INSERT INTO app.users(id, email, normalized_email, password_hash, display_name)"
            + " VALUES (?, ?, ?, ?, 'Owner')",
        userId,
        suffix + "@example.test",
        suffix + "@example.test",
        "password-hash-value-" + suffix);
    jdbc.update(
        "INSERT INTO app.organizations(id, name, slug, created_by_user_id) VALUES (?, 'Org', ?, ?)",
        organizationId,
        "org-" + suffix,
        userId);
    jdbc.update(
        "INSERT INTO app.organization_memberships(organization_id, user_id, role) VALUES (?, ?, 'OWNER')",
        organizationId,
        userId);
    jdbc.update(
        "INSERT INTO app.workspaces(id, organization_id, name, slug, created_by_user_id)"
            + " VALUES (?, ?, 'Workspace', ?, ?)",
        workspaceId,
        organizationId,
        "workspace-" + suffix,
        userId);
    jdbc.update(
        "INSERT INTO app.workspace_queries(id, workspace_id, query_id) VALUES (?, ?, ?)",
        workspaceQueryId,
        workspaceId,
        queryId);
    jdbc.update(
        """
        INSERT INTO app.workspace_targets(
          id, workspace_id, provider_id, surface_id, model_id,
          credential_profile_id
        ) VALUES (?, ?, 'gemini', 'generate-content', 'orchestration-model', 'gemini')
        """,
        targetId,
        workspaceId);
    jdbc.update(
        """
        INSERT INTO app.workspace_protocol_variants(
          id, workspace_id, protocol_key, version, web_search, max_output_tokens
        ) VALUES (?, ?, 'organic', '1.0', 'AUTO', 512)
        """,
        protocolId,
        workspaceId);
    jdbc.update(
        """
        INSERT INTO app.executions(
          id, organization_id, workspace_id, created_by_user_id,
          idempotency_key, request_sha256, status, configuration,
          canonical_configuration, configuration_sha256, repetitions,
          logical_samples, locale, analysis_profile,
          analysis_context_id, analysis_context_sha256
        ) VALUES (?, ?, ?, ?, ?, ?, 'CAPTURING', '{}'::jsonb, '{}', ?, 1, 1,
                  '{}'::jsonb, '{}'::jsonb, ?, ?)
        """,
        executionId,
        organizationId,
        workspaceId,
        userId,
        "execution-" + suffix,
        HASH,
        HASH,
        contextId,
        "b".repeat(64));
    jdbc.update(
        """
        INSERT INTO app.execution_items(
          id, organization_id, workspace_id, execution_id,
          workspace_query_id, query_revision_id, target_id,
          protocol_variant_id, repetition_index, status,
          target_snapshot, protocol_variant_snapshot
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'PLANNED', '{}'::jsonb, '{}'::jsonb)
        """,
        itemId,
        organizationId,
        workspaceId,
        executionId,
        workspaceQueryId,
        queryRevisionId,
        targetId,
        protocolId);
    jdbc.update(
        """
        INSERT INTO public.probe_requests(
          id, idempotency_key, content_sha256, query_revision_id, specification
        ) VALUES (?, ?, ?, ?, '{}'::jsonb)
        """,
        requestId,
        "capture-" + suffix,
        HASH,
        queryRevisionId);
    jdbc.update(
        """
        INSERT INTO public.probe_jobs(
          id, request_id, target_index, replicate_index,
          provider_id, surface_id, model_id, credential_profile_id,
          snapshot, state, max_attempts, timeout_seconds
        ) VALUES (?, ?, 0, 1, 'gemini', 'generate-content',
                  'orchestration-model', 'gemini', '{}'::jsonb, 'PENDING', 3, 30)
        """,
        jobId,
        requestId);
    UUID claimToken = UUID.randomUUID();
    jdbc.update("UPDATE app.executions SET orchestration_claim_token = ?, "
        + "orchestration_claim_expires_at = clock_timestamp() + interval '2 minutes' WHERE id = ?",
        claimToken, executionId);
    return new Fixture(
        executionId,
        itemId,
        requestId,
        jobId,
        queryRevisionId,
        contextId, claimToken);
  }

  private UUID captureRun(Fixture fixture, int attempt, String outcome) {
    UUID artifactId = UUID.randomUUID();
    UUID runId = UUID.randomUUID();
    UUID reservationToken = UUID.randomUUID();
    jdbc.update(
        """
        INSERT INTO public.probe_artifacts(
          id, job_id, attempt_number, kind, body, byte_length,
          content_type, headers, sha256, sanitization_version,
          sanitized, hash_scope
        ) VALUES (?, ?, ?, 'REQUEST', ?::bytea, 0, 'application/json',
                  '{}'::jsonb, ?, '1.0', true, 'SANITIZED_BODY')
        """,
        artifactId,
        fixture.jobId(),
        attempt,
        new byte[0],
        HASH);
    jdbc.update(
        """
        INSERT INTO public.execution_attempts(
          job_id, attempt_number, reservation_token, request_artifact_id,
          started_at, adapter_version, engine_version, runtime_build, endpoint
        ) VALUES (?, ?, ?, ?, clock_timestamp(), '1.0', '1.0', 'test', 'https://example.test')
        """,
        fixture.jobId(),
        attempt,
        reservationToken,
        artifactId);
    jdbc.update(
        """
        INSERT INTO public.probe_runs(
          id, job_id, request_id, attempt_number, outcome,
          started_at, finished_at, request_artifact_id,
          record, canonical_record, record_sha256
        ) VALUES (?, ?, ?, ?, ?, clock_timestamp(), clock_timestamp(), ?,
                  '{}'::jsonb, '{}', ?)
        """,
        runId,
        fixture.jobId(),
        fixture.requestId(),
        attempt,
        outcome,
        artifactId,
        HASH);
    return runId;
  }

  private record Fixture(
      UUID executionId,
      UUID itemId,
      UUID requestId,
      UUID jobId,
      UUID queryRevisionId,
      UUID contextId, UUID claimToken) {}
}
