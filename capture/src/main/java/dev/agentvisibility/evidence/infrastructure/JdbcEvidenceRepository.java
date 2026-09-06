package dev.agentvisibility.evidence.infrastructure;

import dev.agentvisibility.evidence.application.EvidenceRepository;
import java.sql.Timestamp;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcEvidenceRepository implements EvidenceRepository {
  private final JdbcTemplate jdbc;

  public JdbcEvidenceRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  public void append(Artifact a) {
    jdbc.update(
        """
        INSERT INTO probe_artifacts(id,job_id,attempt_number,kind,body,byte_length,content_type,headers,sha256,sanitization_version,sanitized,hash_scope)
        VALUES (?,?,?,?,?,?,?,?::jsonb,?,?,?,?)
        """,
        a.id(),
        a.jobId(),
        a.attemptNumber(),
        a.kind(),
        a.body(),
        a.body().length,
        a.contentType(),
        a.headers(),
        a.sha256(),
        a.sanitizationVersion(),
        a.sanitized(),
        a.hashScope());
  }

  public void append(Run r) {
    jdbc.update(
        """
        INSERT INTO probe_runs(id,job_id,request_id,attempt_number,outcome,http_status,started_at,finished_at,elapsed_ms,
          request_artifact_id,response_artifact_id,record,canonical_record,record_sha256)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?::jsonb,?,?)
        """,
        r.id(),
        r.jobId(),
        r.requestId(),
        r.attemptNumber(),
        r.outcome(),
        r.httpStatus(),
        Timestamp.from(r.startedAt()),
        Timestamp.from(r.finishedAt()),
        r.elapsedMs(),
        r.requestArtifactId(),
        r.responseArtifactId(),
        r.canonicalRecord(),
        r.canonicalRecord(),
        r.recordHash());
  }

  public String artifactHash(UUID id) {
    return jdbc.queryForObject("SELECT sha256 FROM probe_artifacts WHERE id=?", String.class, id);
  }
}
