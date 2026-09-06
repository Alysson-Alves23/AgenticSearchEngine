package dev.agentvisibility.evidence.infrastructure;

import dev.agentvisibility.evidence.application.CaptureReadRepository;
import dev.agentvisibility.shared.Json;
import java.sql.*;
import java.util.*;
import org.springframework.jdbc.core.*;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcCaptureReadRepository implements CaptureReadRepository {
  private static final String JOB_COLUMNS =
      "id,request_id,target_index,replicate_index,provider_id,surface_id,model_id,credential_profile_id,snapshot,state,attempt_number,max_attempts,timeout_seconds,cancel_requested,available_at,created_at,finished_at";
  private static final String ARTIFACT_COLUMNS =
      "id,job_id,attempt_number,kind,byte_length,content_type,headers,sha256,sanitization_version,sanitized,hash_scope,created_at";
  private final JdbcTemplate jdbc;
  private final Json json;

  public JdbcCaptureReadRepository(JdbcTemplate jdbc, Json json) {
    this.jdbc = jdbc;
    this.json = json;
  }

  private Map<String, Object> row(ResultSet rs, int number) throws SQLException {
    Map<String, Object> result = new LinkedHashMap<>();
    for (int i = 1; i <= rs.getMetaData().getColumnCount(); i++) {
      Object value = rs.getObject(i);
      String type = rs.getMetaData().getColumnTypeName(i);
      if (value instanceof Timestamp t) value = t.toInstant();
      else if (value != null && (type.equals("jsonb") || type.equals("json")))
        value = json.tree(value.toString());
      result.put(rs.getMetaData().getColumnLabel(i), value);
    }
    return result;
  }

  private Optional<Map<String, Object>> one(String sql, UUID id) {
    return jdbc.query(sql, this::row, id).stream().findFirst();
  }

  public Optional<Map<String, Object>> probe(UUID id) {
    return one(
        "SELECT id,query_revision_id,specification,created_at FROM probe_requests WHERE id=?", id);
  }

  public Optional<Map<String, Object>> job(UUID id) {
    return one("SELECT " + JOB_COLUMNS + " FROM probe_jobs WHERE id=?", id);
  }

  public Optional<Map<String, Object>> run(UUID id) {
    return one("SELECT * FROM probe_runs WHERE id=?", id);
  }

  public Optional<Map<String, Object>> artifact(UUID id) {
    return one("SELECT " + ARTIFACT_COLUMNS + " FROM probe_artifacts WHERE id=?", id);
  }

  public Optional<ArtifactBody> body(UUID id) {
    return jdbc
        .query(
            "SELECT body,content_type,sha256 FROM probe_artifacts WHERE id=?",
            (r, n) -> new ArtifactBody(r.getBytes(1), r.getString(2), r.getString(3)),
            id)
        .stream()
        .findFirst();
  }

  public List<Map<String, Object>> probes(int limit, int offset) {
    return jdbc.query(
        "SELECT id,query_revision_id,specification,created_at FROM probe_requests ORDER BY"
            + " created_at,id LIMIT ? OFFSET ?",
        this::row,
        limit,
        offset);
  }

  public List<Map<String, Object>> jobs(UUID requestId, String state, int limit, int offset) {
    return jdbc.query(
        "SELECT "
            + JOB_COLUMNS
            + " FROM probe_jobs WHERE (?::uuid IS NULL OR request_id=?) AND (?::text IS NULL OR"
            + " state=?) ORDER BY created_at,id LIMIT ? OFFSET ?",
        this::row,
        requestId,
        requestId,
        state,
        state,
        limit,
        offset);
  }

  public List<Map<String, Object>> runs(
      UUID requestId, UUID jobId, String outcome, int limit, int offset) {
    return jdbc.query(
        "SELECT * FROM probe_runs WHERE (?::uuid IS NULL OR request_id=?) AND (?::uuid IS NULL OR"
            + " job_id=?) AND (?::text IS NULL OR outcome=?) ORDER BY created_at,id LIMIT ? OFFSET"
            + " ?",
        this::row,
        requestId,
        requestId,
        jobId,
        jobId,
        outcome,
        outcome,
        limit,
        offset);
  }

  public List<Map<String, Object>> artifacts(UUID jobId, int limit, int offset) {
    return jdbc.query(
        "SELECT "
            + ARTIFACT_COLUMNS
            + " FROM probe_artifacts WHERE (?::uuid IS NULL OR job_id=?) ORDER BY created_at,id"
            + " LIMIT ? OFFSET ?",
        this::row,
        jobId,
        jobId,
        limit,
        offset);
  }
}
