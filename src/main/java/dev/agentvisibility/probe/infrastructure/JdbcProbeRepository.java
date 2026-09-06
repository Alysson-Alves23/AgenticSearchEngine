package dev.agentvisibility.probe.infrastructure;

import dev.agentvisibility.probe.application.ProbeRepository;
import dev.agentvisibility.shared.*;
import java.util.*;
import org.springframework.jdbc.core.*;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcProbeRepository implements ProbeRepository {
  private final JdbcTemplate jdbc;
  private final RowMapper<Revision> revisionMapper =
      (r, n) ->
          new Revision(
              r.getObject("id", UUID.class),
              r.getObject("query_id", UUID.class),
              r.getInt("revision"),
              r.getString("query_text"),
              r.getTimestamp("created_at").toInstant());

  public JdbcProbeRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  public Revision createQuery(String text) {
    UUID id = Ids.next();
    jdbc.update("INSERT INTO queries(id) VALUES (?)", id);
    return addRevision(id, text);
  }

  public Revision addRevision(UUID queryId, String text) {
    if (jdbc.queryForList("SELECT id FROM queries WHERE id=? FOR UPDATE", queryId).isEmpty())
      throw ApiException.missing("queryId");
    int number =
        jdbc.queryForObject(
            "SELECT COALESCE(MAX(revision),0)+1 FROM query_revisions WHERE query_id=?",
            Integer.class,
            queryId);
    UUID id = Ids.next();
    jdbc.update(
        "INSERT INTO query_revisions(id,query_id,revision,query_text) VALUES (?,?,?,?)",
        id,
        queryId,
        number,
        text);
    return revision(id).orElseThrow();
  }

  public Optional<Revision> revision(UUID id) {
    return jdbc.query("SELECT * FROM query_revisions WHERE id=?", revisionMapper, id).stream()
        .findFirst();
  }

  public List<Revision> revisions(UUID queryId) {
    return jdbc.query(
        "SELECT * FROM query_revisions WHERE query_id=? ORDER BY revision",
        revisionMapper,
        queryId);
  }

  public void lockIdempotencyKey(String key) {
    jdbc.queryForList("SELECT pg_advisory_xact_lock(hashtextextended(?,0))", key);
  }

  public Optional<Submission> existing(String key) {
    return jdbc
        .query(
            "SELECT id,content_sha256 FROM probe_requests WHERE idempotency_key=?",
            (r, n) ->
                new Submission(
                    r.getObject("id", UUID.class), r.getString("content_sha256"), List.of()),
            key)
        .stream()
        .findFirst()
        .map(v -> new Submission(v.id(), v.contentHash(), jobIds(v.id())));
  }

  public Submission create(
      UUID id, String key, String hash, UUID revision, String spec, List<NewJob> jobs) {
    jdbc.update(
        "INSERT INTO"
            + " probe_requests(id,idempotency_key,content_sha256,query_revision_id,specification)"
            + " VALUES (?,?,?,?,?::jsonb)",
        id,
        key,
        hash,
        revision,
        spec);
    for (NewJob j : jobs)
      jdbc.update(
          """
          INSERT INTO probe_jobs(id,request_id,target_index,replicate_index,provider_id,surface_id,model_id,
            credential_profile_id,snapshot,state,max_attempts,timeout_seconds)
          VALUES (?,?,?,?,?,?,?,?,?::jsonb,'PENDING',?,?)
          """,
          j.id(),
          id,
          j.targetIndex(),
          j.replicateIndex(),
          j.provider(),
          j.surface(),
          j.model(),
          j.credentialProfileId(),
          j.snapshot(),
          j.maxAttempts(),
          j.timeoutSeconds());
    return new Submission(id, hash, jobs.stream().map(NewJob::id).toList());
  }

  private List<UUID> jobIds(UUID id) {
    return jdbc.query(
        "SELECT id FROM probe_jobs WHERE request_id=? ORDER BY target_index,replicate_index",
        (r, n) -> r.getObject(1, UUID.class),
        id);
  }
}
