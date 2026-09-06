package dev.agentvisibility.evidence.application;

import java.time.Instant;
import java.util.UUID;

public interface EvidenceRepository {
  record Artifact(
      UUID id,
      UUID jobId,
      int attemptNumber,
      String kind,
      byte[] body,
      String contentType,
      String headers,
      String sha256,
      String sanitizationVersion,
      boolean sanitized,
      String hashScope) {}

  record Run(
      UUID id,
      UUID jobId,
      UUID requestId,
      int attemptNumber,
      String outcome,
      Integer httpStatus,
      Instant startedAt,
      Instant finishedAt,
      Long elapsedMs,
      UUID requestArtifactId,
      UUID responseArtifactId,
      String canonicalRecord,
      String recordHash) {}

  void append(Artifact artifact);

  void append(Run run);

  String artifactHash(UUID id);
}
