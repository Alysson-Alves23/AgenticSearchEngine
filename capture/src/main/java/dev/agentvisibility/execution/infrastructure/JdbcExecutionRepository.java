package dev.agentvisibility.execution.infrastructure;

import dev.agentvisibility.execution.application.ExecutionRepository;
import dev.agentvisibility.execution.domain.ReservedJob;
import dev.agentvisibility.shared.*;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import org.springframework.jdbc.core.*;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcExecutionRepository implements ExecutionRepository {
  private final JdbcTemplate jdbc;
  private final RowMapper<ReservedJob> mapper =
      (r, n) ->
          new ReservedJob(
              r.getObject("id", UUID.class),
              r.getObject("request_id", UUID.class),
              r.getObject("reservation_token", UUID.class),
              r.getString("worker_id"),
              r.getString("snapshot"),
              r.getString("credential_profile_id"),
              r.getInt("attempt_number"),
              r.getInt("max_attempts"),
              r.getInt("timeout_seconds"),
              r.getInt("replicate_index"));

  public JdbcExecutionRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  public Optional<ReservedJob> reserve(
      String worker, int concurrency, int startsPerMinute, int leaseSeconds) {
    // Admission is global to the database, including separate JVM workers.
    jdbc.queryForList("SELECT pg_advisory_xact_lock(742190112)");
    if (jdbc.queryForObject("SELECT count(*) FROM probe_jobs WHERE state='RUNNING'", Long.class)
        >= concurrency) return Optional.empty();
    var candidates =
        jdbc.query(
            """
            SELECT * FROM probe_jobs j WHERE state IN ('PENDING','RETRY_WAIT') AND available_at<=clock_timestamp()
              AND NOT cancel_requested
              AND NOT EXISTS (SELECT 1 FROM credential_limits c WHERE c.profile_id=j.credential_profile_id
                AND c.starts>=? AND c.window_started_at>clock_timestamp()-interval '60 seconds')
              ORDER BY available_at,created_at,id LIMIT 100 FOR UPDATE SKIP LOCKED
            """,
            mapper,
            startsPerMinute);
    for (var candidate : candidates) {
      String profile = candidate.credentialProfileId();
      jdbc.update(
          "INSERT INTO credential_limits(profile_id,window_started_at,starts) VALUES"
              + " (?,clock_timestamp(),0) ON CONFLICT DO NOTHING",
          profile);
      jdbc.queryForList(
          "SELECT profile_id FROM credential_limits WHERE profile_id=? FOR UPDATE", profile);
      jdbc.update(
          "UPDATE credential_limits SET starts=0,window_started_at=clock_timestamp() WHERE"
              + " profile_id=? AND window_started_at<=clock_timestamp()-interval '60 seconds'",
          profile);
      if (jdbc.queryForObject(
              "SELECT starts FROM credential_limits WHERE profile_id=?", Integer.class, profile)
          >= startsPerMinute) continue;
      jdbc.update("UPDATE credential_limits SET starts=starts+1 WHERE profile_id=?", profile);
      UUID token = Ids.next();
      jdbc.update(
          """
          UPDATE probe_jobs SET state='RUNNING',attempt_number=attempt_number+1,reservation_token=?,worker_id=?,
            lease_until=clock_timestamp()+make_interval(secs=>?) WHERE id=?
          """,
          token,
          worker,
          leaseSeconds,
          candidate.id());
      return jdbc.query("SELECT * FROM probe_jobs WHERE id=?", mapper, candidate.id()).stream()
          .findFirst();
    }
    return Optional.empty();
  }

  public Optional<OwnedJob> lockOwned(ReservedJob job) {
    return jdbc
        .query(
            "SELECT * FROM probe_jobs WHERE id=? AND state='RUNNING' AND reservation_token=? AND"
                + " lease_until>clock_timestamp() FOR UPDATE",
            (r, n) -> new OwnedJob(mapper.mapRow(r, n), r.getBoolean("cancel_requested")),
            job.id(),
            job.token())
        .stream()
        .findFirst();
  }

  public Optional<Attempt> attempt(ReservedJob job) {
    return jdbc
        .query(
            "SELECT * FROM execution_attempts WHERE job_id=? AND attempt_number=?",
            (r, n) ->
                new Attempt(
                    r.getObject("request_artifact_id", UUID.class),
                    r.getTimestamp("started_at").toInstant(),
                    r.getString("adapter_version"),
                    r.getString("engine_version"),
                    r.getString("runtime_build"),
                    r.getString("endpoint")),
            job.id(),
            job.attemptNumber())
        .stream()
        .findFirst();
  }

  public void begin(ReservedJob job, Attempt attempt) {
    jdbc.update(
        "INSERT INTO"
            + " execution_attempts(job_id,attempt_number,reservation_token,request_artifact_id,started_at,adapter_version,engine_version,runtime_build,endpoint)"
            + " VALUES (?,?,?,?,?,?,?,?,?)",
        job.id(),
        job.attemptNumber(),
        job.token(),
        attempt.requestArtifactId(),
        Timestamp.from(attempt.startedAt()),
        attempt.adapterVersion(),
        attempt.engineVersion(),
        attempt.runtimeBuild(),
        attempt.endpoint());
  }

  public void finish(ReservedJob job, String state, Instant nextAttempt) {
    jdbc.update(
        """
        UPDATE probe_jobs SET state=?,available_at=COALESCE(?,available_at),finished_at=CASE WHEN ?='RETRY_WAIT' THEN NULL ELSE clock_timestamp() END,
          reservation_token=NULL,lease_until=NULL WHERE id=? AND reservation_token=?
        """,
        state,
        nextAttempt == null ? null : Timestamp.from(nextAttempt),
        state,
        job.id(),
        job.token());
  }

  public void releaseUnstarted(ReservedJob job, boolean cancelled) {
    jdbc.update(
        """
        UPDATE probe_jobs SET state=CASE WHEN cancel_requested OR ? THEN 'CANCELLED' ELSE 'PENDING' END,
        attempt_number=attempt_number-1,reservation_token=NULL,lease_until=NULL,
        finished_at=CASE WHEN cancel_requested OR ? THEN clock_timestamp() ELSE NULL END WHERE id=? AND reservation_token=?
        """,
        cancelled,
        cancelled,
        job.id(),
        job.token());
  }

  public boolean heartbeat(ReservedJob job, int leaseSeconds) {
    return jdbc.update(
            "UPDATE probe_jobs SET lease_until=clock_timestamp()+make_interval(secs=>?) WHERE id=?"
                + " AND reservation_token=? AND state='RUNNING' AND lease_until>clock_timestamp()",
            leaseSeconds,
            job.id(),
            job.token())
        == 1;
  }

  public List<ReservedJob> lockExpired() {
    return jdbc.query(
        "SELECT * FROM probe_jobs WHERE state='RUNNING' AND lease_until<=clock_timestamp() ORDER BY"
            + " lease_until LIMIT 100 FOR UPDATE SKIP LOCKED",
        mapper);
  }

  public String cancel(UUID id) {
    var states =
        jdbc.queryForList("SELECT state FROM probe_jobs WHERE id=? FOR UPDATE", String.class, id);
    if (states.isEmpty()) throw ApiException.missing("jobId");
    String state = states.getFirst();
    if (Set.of("COMPLETED", "FAILED", "CANCELLED").contains(state)) return state;
    String next = state.equals("RUNNING") ? state : "CANCELLED";
    jdbc.update(
        "UPDATE probe_jobs SET cancel_requested=true,state=?,finished_at=CASE WHEN ?='CANCELLED'"
            + " THEN clock_timestamp() ELSE finished_at END WHERE id=?",
        next,
        next,
        id);
    return next;
  }

  public long queuedCount() {
    return jdbc.queryForObject(
        "SELECT count(*) FROM probe_jobs WHERE state IN ('PENDING','RETRY_WAIT')", Long.class);
  }
}
