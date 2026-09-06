package dev.agentvisibility.evidence.application;

import dev.agentvisibility.shared.ApiException;
import java.util.*;
import org.springframework.stereotype.Service;

@Service
public class CaptureQueries {
  private final CaptureReadRepository repository;

  public CaptureQueries(CaptureReadRepository repository) {
    this.repository = repository;
  }

  public Map<String, Object> probe(UUID id) {
    return repository.probe(id).orElseThrow(() -> ApiException.missing("probeId"));
  }

  public Map<String, Object> job(UUID id) {
    return repository.job(id).orElseThrow(() -> ApiException.missing("jobId"));
  }

  public Map<String, Object> run(UUID id) {
    return repository.run(id).orElseThrow(() -> ApiException.missing("runId"));
  }

  public Map<String, Object> artifact(UUID id) {
    return repository.artifact(id).orElseThrow(() -> ApiException.missing("artifactId"));
  }

  public CaptureReadRepository.ArtifactBody body(UUID id) {
    return repository.body(id).orElseThrow(() -> ApiException.missing("artifactId"));
  }

  public List<Map<String, Object>> probes(int limit, int offset) {
    page(limit, offset);
    return repository.probes(limit, offset);
  }

  public List<Map<String, Object>> jobs(UUID requestId, String state, int limit, int offset) {
    page(limit, offset);
    return repository.jobs(requestId, state, limit, offset);
  }

  public List<Map<String, Object>> runs(
      UUID requestId, UUID jobId, String outcome, int limit, int offset) {
    page(limit, offset);
    return repository.runs(requestId, jobId, outcome, limit, offset);
  }

  public List<Map<String, Object>> artifacts(UUID jobId, int limit, int offset) {
    page(limit, offset);
    return repository.artifacts(jobId, limit, offset);
  }

  private void page(int limit, int offset) {
    if (limit < 1 || limit > 200 || offset < 0)
      throw ApiException.invalid("pagination", "Limit must be 1..200 and offset nonnegative");
  }
}
