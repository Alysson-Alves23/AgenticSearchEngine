package dev.agentvisibility.evidence.api;

import dev.agentvisibility.evidence.application.CaptureQueries;
import dev.agentvisibility.execution.application.ExecutionTransactions;
import java.util.*;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class CaptureQueryController {
  private final CaptureQueries queries;
  private final ExecutionTransactions execution;

  public CaptureQueryController(CaptureQueries queries, ExecutionTransactions execution) {
    this.queries = queries;
    this.execution = execution;
  }

  @GetMapping("/probes/{id}")
  public Map<String, Object> probe(@PathVariable UUID id) {
    return queries.probe(id);
  }

  @GetMapping("/jobs/{id}")
  public Map<String, Object> job(@PathVariable UUID id) {
    return queries.job(id);
  }

  @GetMapping("/runs/{id}")
  public Map<String, Object> run(@PathVariable UUID id) {
    return queries.run(id);
  }

  @GetMapping("/artifacts/{id}")
  public Map<String, Object> artifact(@PathVariable UUID id) {
    return queries.artifact(id);
  }

  @GetMapping("/artifacts/{id}/body")
  public ResponseEntity<byte[]> body(@PathVariable UUID id) {
    var result = queries.body(id);
    MediaType type;
    try {
      type = MediaType.parseMediaType(result.contentType());
    } catch (InvalidMediaTypeException e) {
      type = MediaType.APPLICATION_OCTET_STREAM;
    }
    return ResponseEntity.ok()
        .contentType(type)
        .eTag(result.sha256())
        .header("Content-Disposition", "attachment; filename=\"" + id + ".bin\"")
        .header("X-Content-Type-Options", "nosniff")
        .body(result.body());
  }

  @GetMapping("/probes")
  public List<Map<String, Object>> probes(
      @RequestParam(defaultValue = "50") int limit, @RequestParam(defaultValue = "0") int offset) {
    return queries.probes(limit, offset);
  }

  @GetMapping("/jobs")
  public List<Map<String, Object>> jobs(
      @RequestParam(required = false) UUID requestId,
      @RequestParam(required = false) String state,
      @RequestParam(defaultValue = "50") int limit,
      @RequestParam(defaultValue = "0") int offset) {
    return queries.jobs(requestId, state, limit, offset);
  }

  @GetMapping("/runs")
  public List<Map<String, Object>> runs(
      @RequestParam(required = false) UUID requestId,
      @RequestParam(required = false) UUID jobId,
      @RequestParam(required = false) String outcome,
      @RequestParam(defaultValue = "50") int limit,
      @RequestParam(defaultValue = "0") int offset) {
    return queries.runs(requestId, jobId, outcome, limit, offset);
  }

  @GetMapping("/artifacts")
  public List<Map<String, Object>> artifacts(
      @RequestParam(required = false) UUID jobId,
      @RequestParam(defaultValue = "50") int limit,
      @RequestParam(defaultValue = "0") int offset) {
    return queries.artifacts(jobId, limit, offset);
  }

  @PostMapping("/jobs/{id}/cancel")
  public Map<String, Object> cancel(@PathVariable UUID id) {
    return Map.of("id", id, "state", execution.cancel(id));
  }
}
