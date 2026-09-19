package dev.agentvisibility.execution.application;

import dev.agentvisibility.evidence.application.*;
import dev.agentvisibility.execution.domain.*;
import dev.agentvisibility.provider.application.ProviderAdapter.*;
import dev.agentvisibility.shared.CaptureSettings;
import io.micrometer.core.instrument.MeterRegistry;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** Short database transactions. No provider network call runs inside these boundaries. */
@Service
public class ExecutionTransactions {
  private final ExecutionRepository repository;
  private final EvidenceWriter evidence;
  private final ArtifactSanitizer sanitizer;
  private final CaptureSettings settings;
  private final MeterRegistry metrics;
  private final dev.agentvisibility.usage.application.CaptureUsage usage;
  private final CompletionPolicy completion = new CompletionPolicy();

  public ExecutionTransactions(
      ExecutionRepository repository,
      EvidenceWriter evidence,
      ArtifactSanitizer sanitizer,
      CaptureSettings settings,
      MeterRegistry metrics, dev.agentvisibility.usage.application.CaptureUsage usage) {
    this.repository = repository;
    this.evidence = evidence;
    this.sanitizer = sanitizer;
    this.settings = settings;
    this.metrics = metrics;
    this.usage = usage;
  }

  public boolean authorized(ReservedJob job) { return usage.authorized(job); }

  @Transactional
  public Optional<ReservedJob> reserve(String worker) {
    return repository.reserve(
        worker, settings.concurrency(), settings.startsPerMinute(), settings.leaseSeconds());
  }

  @Transactional
  public boolean begin(ReservedJob job, PreparedRequest request) {
    var owned = repository.lockOwned(job);
    if (owned.isEmpty()) return false;
    if (owned.get().cancelRequested()) {
      repository.releaseUnstarted(job, true);
      return false;
    }
    if (repository.attempt(job).isPresent()) return false;
    UUID artifact =
        evidence.artifact(job, "REQUEST", sanitizer.sanitize(request.body(), request.headers()));
    repository.begin(
        job,
        new ExecutionRepository.Attempt(
            artifact,
            Instant.now(),
            request.adapterVersion(),
            settings.engineVersion(),
            settings.runtimeBuild(),
            request.endpoint().toString()));
    return true;
  }

  @Transactional
  public Optional<UUID> complete(
      ReservedJob job,
      TransportResult result,
      ArtifactSanitizer.Sanitized body,
      ResponseMetadata metadata,
      String failureCode, boolean dispatched) {
    var owned = repository.lockOwned(job);
    if (owned.isEmpty()) return Optional.empty();
    var attempt = repository.attempt(job).orElseThrow();
    UUID response = body == null ? null : evidence.artifact(job, "RESPONSE", body);
    UUID run = evidence.record(job, attempt, result, response, metadata, failureCode);
    boolean success =
        result.outcome() == TransportResult.Outcome.RESPONSE
            && metadata != null
            && metadata.valid()
            && metadata.completed();
    var decision =
        completion.decide(
            result, success, owned.get().cancelRequested(), job.attemptNumber(), job.maxAttempts());
    repository.finish(job, decision.state().name(), decision.nextAttempt());
    if (dispatched) usage.committed(job, run, metadata == null ? null : metadata.usageJson());
    afterCommit(
        () -> {
          metrics.counter("capture.job.transitions", "state", decision.state().name()).increment();
          if (decision.state() == CompletionPolicy.State.RETRY_WAIT)
            metrics.counter("capture.retries.scheduled").increment();
        });
    return Optional.of(run);
  }

  /**
   * Converts an unexpected worker exception into a terminal job state.
   *
   * <p>This path is intentionally separate from provider completion: malformed snapshots and
   * adapter/configuration bugs can fail before an execution attempt exists. Leaving the lease in
   * RUNNING in that case permanently consumes worker capacity until the lease expires and the job
   * is retried.
   */
  @Transactional
  public boolean failUnexpected(ReservedJob job, String failureCode) {
    var owned = repository.lockOwned(job);
    if (owned.isEmpty()) return false;
    var attempt = repository.attempt(job);
    if (attempt.isPresent()) {
      var result =
          new TransportResult(
              TransportResult.Outcome.INTERNAL_ERROR,
              null,
              null,
              Map.of(),
              Instant.now(),
              null);
      evidence.record(job, attempt.get(), result, null, null, failureCode);
    }
    repository.finish(job, "FAILED", null);
    afterCommit(() -> metrics.counter("capture.attempts", "outcome", "INTERNAL_ERROR").increment());
    return true;
  }

  @Transactional
  public boolean heartbeat(ReservedJob job) {
    return repository.heartbeat(job, settings.leaseSeconds());
  }

  @Transactional
  public String cancel(UUID jobId) {
    return repository.cancel(jobId);
  }

  @Transactional
  public int recover() {
    var expired = repository.lockExpired();
    for (var job : expired) {
      var attempt = repository.attempt(job);
      if (attempt.isEmpty()) {
        repository.releaseUnstarted(job, false);
        continue;
      }
      var result =
          new TransportResult(
              TransportResult.Outcome.INTERRUPTED, null, null, Map.of(), Instant.now(), null);
      evidence.record(job, attempt.get(), result, null, null, "WORKER_LOST_RESPONSE_NOT_PRESERVED");
      repository.finish(job, "FAILED", null);
      afterCommit(() -> metrics.counter("capture.attempts.recovered").increment());
    }
    return expired.size();
  }

  private void afterCommit(Runnable action) {
    TransactionSynchronizationManager.registerSynchronization(
        new TransactionSynchronization() {
          @Override
          public void afterCommit() {
            action.run();
          }
        });
  }
}
