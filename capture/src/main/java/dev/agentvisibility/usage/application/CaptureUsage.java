package dev.agentvisibility.usage.application;

import dev.agentvisibility.execution.domain.ReservedJob;
import java.util.UUID;

/** Operational accounting; unknown provider outcomes retain their reservation. */
public interface CaptureUsage {
  boolean authorized(ReservedJob job);
  void committed(ReservedJob job, UUID runId, String providerUsageJson);
}
