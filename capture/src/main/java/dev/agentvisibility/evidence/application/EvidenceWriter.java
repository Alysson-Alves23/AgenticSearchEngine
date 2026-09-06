package dev.agentvisibility.evidence.application;

import dev.agentvisibility.execution.application.ExecutionRepository.Attempt;
import dev.agentvisibility.execution.domain.*;
import dev.agentvisibility.provider.application.ProviderAdapter.ResponseMetadata;
import dev.agentvisibility.shared.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.stereotype.Service;

@Service
public class EvidenceWriter {
  private final EvidenceRepository repository;
  private final ArtifactSanitizer sanitizer;
  private final Json json;

  public EvidenceWriter(EvidenceRepository repository, ArtifactSanitizer sanitizer, Json json) {
    this.repository = repository;
    this.sanitizer = sanitizer;
    this.json = json;
  }

  public UUID artifact(ReservedJob job, String kind, ArtifactSanitizer.Sanitized data) {
    UUID id = Ids.next();
    repository.append(
        new EvidenceRepository.Artifact(
            id,
            job.id(),
            job.attemptNumber(),
            kind,
            data.body(),
            data.headers().getOrDefault("content-type", "application/octet-stream"),
            json.write(data.headers()),
            Json.sha256(data.body()),
            data.version(),
            data.changed(),
            data.bodyChanged() ? "SANITIZED_BODY" : "CAPTURED_BODY"));
    return id;
  }

  public UUID record(
      ReservedJob job,
      Attempt attempt,
      TransportResult result,
      UUID responseArtifactId,
      ResponseMetadata metadata,
      String failureCode) {
    UUID id = Ids.next();
    Map<String, Object> record = new LinkedHashMap<>();
    record.put("schema_version", "probe-run/1.0");
    record.put("hash_version", "sorted-json/1.0");
    record.put("run_id", id);
    record.put("job_id", job.id());
    record.put("request_id", job.requestId());
    record.put("attempt_number", job.attemptNumber());
    record.put("replicate_index", job.replicateIndex());
    var safeSnapshot =
        sanitizer.sanitize(job.snapshot().getBytes(StandardCharsets.UTF_8), Map.of());
    record.put("snapshot", json.tree(new String(safeSnapshot.body(), StandardCharsets.UTF_8)));
    record.put("snapshot_sanitized", safeSnapshot.changed());
    record.put("started_at", attempt.startedAt());
    record.put("finished_at", result.finishedAt());
    record.put("elapsed_ms", result.elapsedMs());
    record.put("transport_outcome", result.outcome());
    record.put("http_status", result.httpStatus());
    record.put("result_uncertain", result.uncertain());
    record.put("failure_code", failureCode);
    record.put("request_artifact_id", attempt.requestArtifactId());
    record.put("response_artifact_id", responseArtifactId);
    record.put("request_sha256", repository.artifactHash(attempt.requestArtifactId()));
    record.put(
        "response_sha256",
        responseArtifactId == null ? null : repository.artifactHash(responseArtifactId));
    record.put("engine_version", attempt.engineVersion());
    record.put("adapter_version", attempt.adapterVersion());
    record.put("runtime_build", attempt.runtimeBuild());
    record.put("worker_instance_id", job.workerId());
    record.put("endpoint", attempt.endpoint());
    record.put("http_method", "POST");
    record.put("reported_model", metadata == null ? null : metadata.reportedModel());
    record.put("provider_status", metadata == null ? null : metadata.providerStatus());
    record.put("provider_request_id", metadata == null ? null : metadata.requestId());
    record.put(
        "usage",
        metadata == null || metadata.usageJson() == null ? null : json.tree(metadata.usageJson()));
    String canonical = json.canonical(record);
    repository.append(
        new EvidenceRepository.Run(
            id,
            job.id(),
            job.requestId(),
            job.attemptNumber(),
            result.outcome().name(),
            result.httpStatus(),
            attempt.startedAt(),
            result.finishedAt(),
            result.elapsedMs(),
            attempt.requestArtifactId(),
            responseArtifactId,
            canonical,
            Json.sha256(canonical)));
    return id;
  }
}
