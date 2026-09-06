package dev.agentvisibility.probe.application;

import java.time.Instant;
import java.util.*;

public interface ProbeRepository {
  record Revision(UUID id, UUID queryId, int revision, String queryText, Instant createdAt) {}

  record Submission(UUID id, String contentHash, List<UUID> jobIds) {}

  record NewJob(
      UUID id,
      int targetIndex,
      int replicateIndex,
      String provider,
      String surface,
      String model,
      String credentialProfileId,
      String snapshot,
      int maxAttempts,
      int timeoutSeconds) {}

  Revision createQuery(String text);

  Revision addRevision(UUID queryId, String text);

  Optional<Revision> revision(UUID id);

  List<Revision> revisions(UUID queryId);

  void lockIdempotencyKey(String key);

  Optional<Submission> existing(String key);

  Submission create(
      UUID id, String key, String hash, UUID revision, String specification, List<NewJob> jobs);
}
