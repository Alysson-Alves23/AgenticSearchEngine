package dev.agentvisibility.execution.application;

import dev.agentvisibility.evidence.application.ArtifactSanitizer;
import dev.agentvisibility.execution.domain.*;
import dev.agentvisibility.probe.domain.ProbeSpecification.Snapshot;
import dev.agentvisibility.provider.application.*;
import dev.agentvisibility.shared.*;
import io.micrometer.core.instrument.MeterRegistry;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.TimeUnit;
import org.slf4j.*;
import org.springframework.stereotype.Service;

@Service
public class ExecuteJob {
  private static final Logger LOG = LoggerFactory.getLogger(ExecuteJob.class);
  private final ExecutionTransactions transactions;
  private final ProviderRegistry adapters;
  private final ProviderTransport transport;
  private final ArtifactSanitizer sanitizer;
  private final CaptureSettings settings;
  private final Json json;
  private final MeterRegistry metrics;

  public ExecuteJob(
      ExecutionTransactions transactions,
      ProviderRegistry adapters,
      ProviderTransport transport,
      ArtifactSanitizer sanitizer,
      CaptureSettings settings,
      Json json,
      MeterRegistry metrics) {
    this.transactions = transactions;
    this.adapters = adapters;
    this.transport = transport;
    this.sanitizer = sanitizer;
    this.settings = settings;
    this.json = json;
    this.metrics = metrics;
  }

  public void execute(ReservedJob job) {
    Snapshot snapshot = json.read(job.snapshot(), Snapshot.class);
    ProviderAdapter adapter = adapters.resolve(snapshot.target());
    var request = adapter.prepare(snapshot);
    if (!transactions.begin(job, request)) return;
    String credential = settings.credential(job.credentialProfileId());
    TransportResult result;
    boolean dispatched = credential != null && !credential.isBlank() && transactions.authorized(job);
    if (!dispatched)
      result =
          new TransportResult(
              TransportResult.Outcome.INTERNAL_ERROR, null, null, Map.of(), Instant.now(), null);
    else {
      try {
        result = transport.send(request, credential, job.timeoutSeconds());
      } catch (RuntimeException e) {
        result =
            new TransportResult(
                TransportResult.Outcome.INTERNAL_ERROR, null, null, Map.of(), Instant.now(), null);
      }
    }
    var safe = result.body() == null ? null : sanitizer.sanitize(result.body(), result.headers());
    var metadata = safe == null ? null : adapter.inspect(safe.body(), safe.headers());
    String failure = null;
    if (result.outcome() == TransportResult.Outcome.RESPONSE) {
      if (metadata == null || !metadata.valid()) failure = "INVALID_PROVIDER_RESPONSE";
      else if (!metadata.completed()) failure = "PROVIDER_NOT_COMPLETED";
    } else failure = result.outcome().name();
    var run = transactions.complete(job, result, safe, metadata, failure, dispatched);
    if (run.isPresent()) {
      metrics.counter("capture.attempts", "outcome", result.outcome().name()).increment();
      if (result.elapsedMs() != null)
        metrics
            .timer("capture.provider.duration", "outcome", result.outcome().name())
            .record(result.elapsedMs(), TimeUnit.MILLISECONDS);
      LOG.atInfo()
          .addKeyValue("job_id", job.id())
          .addKeyValue("run_id", run.get())
          .addKeyValue("attempt", job.attemptNumber())
          .addKeyValue("outcome", result.outcome())
          .log("Probe attempt recorded");
    }
  }
}
