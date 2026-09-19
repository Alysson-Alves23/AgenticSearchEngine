package dev.agentvisibility.execution.infrastructure;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;
import static org.assertj.core.api.Assertions.assertThat;

import dev.agentvisibility.execution.application.*;
import dev.agentvisibility.execution.domain.ReservedJob;
import dev.agentvisibility.shared.CaptureSettings;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

class JobWorkerTest {
  @Test
  void unexpectedExecutionFailureIsFinalizedAndDoesNotLeaveWorkerSlotOccupied()
      throws InterruptedException {
    CaptureSettings settings = mock(CaptureSettings.class);
    ExecutionTransactions transactions = mock(ExecutionTransactions.class);
    ExecutionRepository repository = mock(ExecutionRepository.class);
    ExecuteJob execute = mock(ExecuteJob.class);
    ReservedJob job = mock(ReservedJob.class);
    CountDownLatch failed = new CountDownLatch(1);
    UUID jobId = UUID.randomUUID();

    when(settings.workerEnabled()).thenReturn(true);
    when(settings.concurrency()).thenReturn(1);
    when(transactions.reserve(any())).thenReturn(Optional.of(job));
    when(job.id()).thenReturn(jobId);
    doThrow(new NullPointerException("malformed snapshot")).when(execute).execute(job);
    doAnswer(
            invocation -> {
              failed.countDown();
              return true;
            })
        .when(transactions)
        .failUnexpected(job, "WORKER_UNEXPECTED_EXCEPTION");

    JobWorker worker =
        new JobWorker(
            settings, transactions, repository, execute, new SimpleMeterRegistry());
    try {
      worker.poll();
      verify(transactions, timeout(2_000)).failUnexpected(job, "WORKER_UNEXPECTED_EXCEPTION");
      verify(execute, timeout(2_000)).execute(job);
      assertThat(failed.await(2, TimeUnit.SECONDS)).isTrue();
    } finally {
      worker.stop();
    }
  }

}
