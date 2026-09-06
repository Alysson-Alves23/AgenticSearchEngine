package dev.agentvisibility.evidence.application;

import java.util.*;

public interface CaptureReadRepository {
  record ArtifactBody(byte[] body, String contentType, String sha256) {}

  Optional<Map<String, Object>> probe(UUID id);

  Optional<Map<String, Object>> job(UUID id);

  Optional<Map<String, Object>> run(UUID id);

  Optional<Map<String, Object>> artifact(UUID id);

  Optional<ArtifactBody> body(UUID id);

  List<Map<String, Object>> probes(int limit, int offset);

  List<Map<String, Object>> jobs(UUID requestId, String state, int limit, int offset);

  List<Map<String, Object>> runs(UUID requestId, UUID jobId, String outcome, int limit, int offset);

  List<Map<String, Object>> artifacts(UUID jobId, int limit, int offset);
}
