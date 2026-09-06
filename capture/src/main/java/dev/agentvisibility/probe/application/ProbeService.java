package dev.agentvisibility.probe.application;

import dev.agentvisibility.probe.domain.ProbeSpecification;
import dev.agentvisibility.probe.domain.ProbeSpecification.*;
import dev.agentvisibility.provider.application.*;
import dev.agentvisibility.shared.*;
import java.time.ZoneId;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ProbeService {
  private final ProbeRepository repository;
  private final CatalogRepository catalog;
  private final ProviderRegistry adapters;
  private final CaptureSettings settings;
  private final Json json;

  public ProbeService(
      ProbeRepository repository,
      CatalogRepository catalog,
      ProviderRegistry adapters,
      CaptureSettings settings,
      Json json) {
    this.repository = repository;
    this.catalog = catalog;
    this.adapters = adapters;
    this.settings = settings;
    this.json = json;
  }

  @Transactional
  public ProbeRepository.Revision createQuery(String text) {
    validateText(text);
    return repository.createQuery(text);
  }

  @Transactional
  public ProbeRepository.Revision addRevision(UUID id, String text) {
    validateText(text);
    return repository.addRevision(id, text);
  }

  public ProbeRepository.Revision revision(UUID id) {
    return repository.revision(id).orElseThrow(() -> ApiException.missing("queryRevisionId"));
  }

  public List<ProbeRepository.Revision> revisions(UUID queryId) {
    return repository.revisions(queryId);
  }

  @Transactional
  public ProbeRepository.Submission submit(String key, ProbeSpecification spec) {
    if (key == null || key.isBlank() || key.length() > 200)
      throw ApiException.invalid("Idempotency-Key", "Required, maximum 200 characters");
    validate(spec);
    String canonical = json.canonical(spec), hash = Json.sha256(canonical);
    repository.lockIdempotencyKey(key);
    var existing = repository.existing(key);
    if (existing.isPresent()) {
      if (!existing.get().contentHash().equals(hash))
        throw new ApiException(409, "Idempotency-Key", "Key already used with different content");
      return existing.get();
    }
    var revision = revision(spec.queryRevisionId());
    List<ProbeRepository.NewJob> jobs = new ArrayList<>();
    for (int targetIndex = 0; targetIndex < spec.targets().size(); targetIndex++) {
      var target = spec.targets().get(targetIndex);
      var available =
          catalog
              .availability(target)
              .orElseThrow(() -> ApiException.invalid("targets", "Unknown execution target"));
      if (!available.active())
        throw ApiException.invalid("targets", "Execution target is inactive");
      if (spec.protocol().webSearch() != SearchMode.OFF && !available.webSearchSupported())
        throw ApiException.invalid("protocol.webSearch", "Target does not support web search");
      adapters.resolve(target).validate(target, spec.protocol());
      String credential = settings.credential(target.credentialProfileId());
      if (credential == null || credential.isBlank())
        throw ApiException.invalid(
            "targets.credentialProfileId", "Credential profile is not configured");
      String snapshot =
          json.write(
              new Snapshot(
                  revision.queryId(),
                  revision.id(),
                  revision.queryText(),
                  target,
                  spec.protocol(),
                  spec.locale()));
      for (int replicate = 1; replicate <= spec.repetitions(); replicate++)
        jobs.add(
            new ProbeRepository.NewJob(
                Ids.next(),
                targetIndex,
                replicate,
                target.provider(),
                target.surface(),
                target.model(),
                target.credentialProfileId(),
                snapshot,
                settings.maxAttempts(),
                settings.timeoutSeconds()));
    }
    return repository.create(Ids.next(), key, hash, spec.queryRevisionId(), canonical, jobs);
  }

  private void validateText(String text) {
    if (text == null || text.isBlank() || text.length() > 32000)
      throw ApiException.invalid("queryText", "Required, maximum 32000 characters");
  }

  private void validate(ProbeSpecification s) {
    if (s == null || s.queryRevisionId() == null)
      throw ApiException.invalid("queryRevisionId", "Required");
    if (s.targets() == null || s.targets().isEmpty() || s.targets().size() > 20)
      throw ApiException.invalid("targets", "Provide 1 to 20 targets");
    if (s.repetitions() < 1 || s.repetitions() > 100 || s.repetitions() * s.targets().size() > 1000)
      throw ApiException.invalid("repetitions", "Use 1 to 100 repetitions and at most 1000 jobs");
    if (new HashSet<>(s.targets()).size() != s.targets().size())
      throw ApiException.invalid("targets", "Duplicate targets");
    for (var t : s.targets())
      if (t.provider() == null
          || t.surface() == null
          || t.model() == null
          || t.credentialProfileId() == null
          || t.credentialProfileId().isBlank())
        throw ApiException.invalid(
            "targets", "Provider, surface, model and credentialProfileId are required");
    if (s.protocol() == null
        || s.protocol().id() == null
        || s.protocol().id().isBlank()
        || s.protocol().version() == null
        || s.protocol().version().isBlank())
      throw ApiException.invalid("protocol", "Id and version are required");
    if (s.protocol().instructions() != null && s.protocol().instructions().length() > 32000)
      throw ApiException.invalid("protocol.instructions", "Maximum 32000 characters");
    if (s.protocol().maxOutputTokens() != null
        && (s.protocol().maxOutputTokens() < 16 || s.protocol().maxOutputTokens() > 32768))
      throw ApiException.invalid("protocol.maxOutputTokens", "Use 16 to 32768");
    if (s.locale() == null
        || s.locale().language() == null
        || !s.locale().language().matches("[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*")
        || s.locale().country() == null
        || !s.locale().country().matches("[A-Z]{2}"))
      throw ApiException.invalid("locale", "Language and ISO country are required");
    try {
      ZoneId.of(s.locale().timezone());
    } catch (Exception e) {
      throw ApiException.invalid("locale.timezone", "Valid timezone required");
    }
  }
}
