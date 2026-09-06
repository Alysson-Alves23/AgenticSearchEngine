package dev.agentvisibility.probe.api;

import dev.agentvisibility.probe.application.*;
import dev.agentvisibility.probe.domain.ProbeSpecification;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.net.URI;
import java.util.*;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class ProbeController {
  private final ProbeService service;

  public ProbeController(ProbeService service) {
    this.service = service;
  }

  public record QueryInput(@NotBlank @Size(max = 32000) String queryText) {}

  public record Accepted(UUID id, List<UUID> jobIds, Map<String, String> links) {}

  @PostMapping("/queries")
  @ResponseStatus(org.springframework.http.HttpStatus.CREATED)
  public ProbeRepository.Revision create(@Valid @RequestBody QueryInput value) {
    return service.createQuery(value.queryText());
  }

  @PostMapping("/queries/{id}/revisions")
  @ResponseStatus(org.springframework.http.HttpStatus.CREATED)
  public ProbeRepository.Revision revise(
      @PathVariable UUID id, @Valid @RequestBody QueryInput value) {
    return service.addRevision(id, value.queryText());
  }

  @GetMapping("/queries/{id}/revisions")
  public List<ProbeRepository.Revision> revisions(@PathVariable UUID id) {
    return service.revisions(id);
  }

  @GetMapping("/query-revisions/{id}")
  public ProbeRepository.Revision revision(@PathVariable UUID id) {
    return service.revision(id);
  }

  @PostMapping("/probes")
  public ResponseEntity<Accepted> submit(
      @RequestHeader(value = "Idempotency-Key", required = false) String key,
      @RequestBody ProbeSpecification spec) {
    var result = service.submit(key, spec);
    String self = "/api/v1/probes/" + result.id();
    return ResponseEntity.accepted()
        .location(URI.create(self))
        .body(
            new Accepted(
                result.id(),
                result.jobIds(),
                Map.of("self", self, "jobs", "/api/v1/jobs?requestId=" + result.id())));
  }
}
