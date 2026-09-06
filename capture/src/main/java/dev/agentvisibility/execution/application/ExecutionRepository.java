package dev.agentvisibility.execution.application;

import dev.agentvisibility.execution.domain.ReservedJob;
import java.time.Instant;
import java.util.*;

public interface ExecutionRepository {
  record Attempt(
      UUID requestArtifactId,
      Instant startedAt,
      String adapterVersion,
      String engineVersion,
      String runtimeBuild,
      String endpoint) {}

  record OwnedJob(ReservedJob job, boolean cancelRequested) {}

  Optional<ReservedJob> reserve(
      String worker, int concurrency, int startsPerMinute, int leaseSeconds);

  Optional<OwnedJob> lockOwned(ReservedJob job);

  Optional<Attempt> attempt(ReservedJob job);

  void begin(ReservedJob job, Attempt attempt);

  void finish(ReservedJob job, String state, Instant nextAttempt);

  void releaseUnstarted(ReservedJob job, boolean cancelled);

  boolean heartbeat(ReservedJob job, int leaseSeconds);

  List<ReservedJob> lockExpired();

  String cancel(UUID id);

  long queuedCount();
}
