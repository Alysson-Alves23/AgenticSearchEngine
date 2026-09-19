package dev.agentvisibility.execution.infrastructure;

import dev.agentvisibility.execution.application.*;
import dev.agentvisibility.execution.domain.ReservedJob;
import dev.agentvisibility.shared.*;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.annotation.PreDestroy;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicLong;
import org.slf4j.*;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class JobWorker {
  private static final Logger LOG = LoggerFactory.getLogger(JobWorker.class);
  private final String workerId = "worker-" + Ids.next();
  private final CaptureSettings settings;
  private final ExecutionTransactions transactions;
  private final ExecutionRepository repository;
  private final ExecuteJob execute;
  private final ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor();
  private final Map<UUID, ReservedJob> active = new ConcurrentHashMap<>();
  private final AtomicLong queueSize = new AtomicLong();
  private volatile boolean stopping;

  public JobWorker(
      CaptureSettings settings,
      ExecutionTransactions transactions,
      ExecutionRepository repository,
      ExecuteJob execute,
      MeterRegistry metrics) {
    this.settings = settings;
    this.transactions = transactions;
    this.repository = repository;
    this.execute = execute;
    metrics.gauge("capture.queue.depth", queueSize);
    metrics.gauge("capture.worker.active", active, Map::size);
  }

  @Scheduled(fixedDelayString = "${capture.poll-ms:1000}")
  public void poll() {
    if (!settings.workerEnabled() || stopping) return;
    try {
      transactions.recover();
      queueSize.set(repository.queuedCount());
      while (active.size() < settings.concurrency() && !stopping) {
        var reserved = transactions.reserve(workerId);
        if (reserved.isEmpty()) break;
        var job = reserved.get();
        active.put(job.id(), job);
        executor.submit(
            () -> {
              try {
                execute.execute(job);
              } catch (Exception e) {
                try {
                  transactions.failUnexpected(job, "WORKER_UNEXPECTED_EXCEPTION");
                } catch (Exception recoveryFailure) {
                  LOG.atError()
                      .setCause(recoveryFailure)
                      .addKeyValue("job_id", job.id())
                      .log("Unable to finalize failed worker job");
                }
                LOG.atError()
                    .setCause(e)
                    .addKeyValue("job_id", job.id())
                    .addKeyValue("exception_type", e.getClass().getSimpleName())
                    .log("Worker job failed unexpectedly");
              } finally {
                active.remove(job.id());
              }
            });
      }
    } catch (Exception e) {
      LOG.atWarn()
          .addKeyValue("exception_type", e.getClass().getSimpleName())
          .log("Worker polling unavailable");
    }
  }

  @Scheduled(fixedDelayString = "${capture.heartbeat-ms:10000}")
  public void heartbeat() {
    for (var job : active.values()) {
      try {
        transactions.heartbeat(job);
      } catch (Exception e) {
        LOG.atWarn().addKeyValue("job_id", job.id()).log("Lease renewal unavailable");
      }
    }
  }

  @PreDestroy
  public void stop() {
    stopping = true;
    executor.shutdown();
    try {
      if (!executor.awaitTermination(settings.timeoutSeconds() + 5L, TimeUnit.SECONDS))
        executor.shutdownNow();
    } catch (InterruptedException e) {
      executor.shutdownNow();
      Thread.currentThread().interrupt();
    }
  }
}
