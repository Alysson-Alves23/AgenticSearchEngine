package dev.agentvisibility.usage.infrastructure;

import dev.agentvisibility.execution.domain.ReservedJob;
import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.usage.application.CaptureUsage;
import dev.agentvisibility.workflow.application.ApplicationExecutionRepository.NewExecution;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

@Repository
public class JdbcUsageLedger implements CaptureUsage {
  private final JdbcTemplate jdbc;
  private final UsageLimits defaults;
  public JdbcUsageLedger(JdbcTemplate jdbc, UsageLimits defaults) { this.jdbc = jdbc; this.defaults = defaults; }

  @Transactional
  public void reserve(NewExecution execution, int attemptsPerItem) {
    jdbc.queryForList("SELECT id FROM app.organizations WHERE id = ? FOR UPDATE", UUID.class, execution.organizationId());
    var configured = jdbc.query("SELECT * FROM app.organization_usage_limits WHERE organization_id = ?",
        (r,n) -> new UsageLimits(r.getInt("max_logical_samples"), r.getInt("max_concurrent_executions"),
          r.getInt("daily_capture_calls"), r.getInt("monthly_capture_calls")), execution.organizationId());
    var limit = configured.isEmpty() ? defaults : configured.getFirst();
    if (execution.logicalSamples() > limit.maxLogicalSamples()) throw new ApiException(429,"logicalSamples","Organization execution sample limit exceeded");
    var concurrent = jdbc.queryForObject("""
        SELECT count(*) FROM app.executions WHERE organization_id = ?
          AND status IN ('CREATED','QUEUED','CAPTURING','ANALYZING','FINALIZING')
        """, Long.class, execution.organizationId());
    if (concurrent > limit.maxConcurrentExecutions()) throw new ApiException(429,"executions","Organization concurrent execution limit reached");
    long[] usage = jdbc.queryForObject("""
        SELECT COALESCE(sum(COALESCE((usage->>'reserved_capture_calls')::bigint,0)
                  - COALESCE((usage->>'committed_capture_calls')::bigint,0)
                  - COALESCE((usage->>'released_capture_calls')::bigint,0)),0),
          COALESCE(sum((usage->>'committed_capture_calls')::bigint) FILTER
            (WHERE created_at >= date_trunc('day', clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'),0),
          COALESCE(sum((usage->>'committed_capture_calls')::bigint) FILTER
            (WHERE created_at >= date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'),0)
        FROM app.usage_ledger WHERE organization_id = ?
        """, (r,n) -> new long[]{r.getLong(1),r.getLong(2),r.getLong(3)}, execution.organizationId());
    long requested = Math.multiplyExact((long) execution.logicalSamples(), attemptsPerItem);
    if (usage[0] + usage[1] + requested > limit.dailyCaptureCalls()
        || usage[0] + usage[2] + requested > limit.monthlyCaptureCalls()) {
      throw new ApiException(429,"captureCalls","Organization Capture budget is exhausted or reserved");
    }
    jdbc.update("""
        INSERT INTO app.usage_ledger(id, organization_id, workspace_id, execution_id, execution_item_id,
            idempotency_key, event_type, provider_id, requested_model, usage)
        SELECT gen_random_uuid(), organization_id, workspace_id, execution_id, id,
            'reserve:' || id, 'RESERVED', target_snapshot->>'provider', target_snapshot->>'requestedModel',
            jsonb_build_object('reserved_capture_calls', ?, 'basis', 'maximum_capture_attempts')
        FROM app.execution_items WHERE execution_id = ?
        ON CONFLICT (organization_id,idempotency_key) DO NOTHING
        """, attemptsPerItem, execution.id());
  }

  public boolean authorized(ReservedJob job) {
    var rows = jdbc.queryForList("""
        SELECT (l.usage->>'reserved_capture_calls')::integer
        FROM public.probe_requests r
        JOIN app.execution_items i ON r.idempotency_key = 'execution:' || i.execution_id || ':item:' || i.id || ':capture-v1'
        JOIN app.usage_ledger l ON l.execution_item_id = i.id AND l.event_type = 'RESERVED'
        WHERE r.id = ?
        """, Integer.class, job.requestId());
    if (!rows.isEmpty()) return job.attemptNumber() <= rows.getFirst();
    var key = jdbc.queryForObject("SELECT idempotency_key FROM public.probe_requests WHERE id = ?", String.class, job.requestId());
    return key != null && !key.startsWith("execution:");
  }

  public void committed(ReservedJob job, UUID runId, String providerUsageJson) {
    jdbc.update("""
        INSERT INTO app.usage_ledger(id, organization_id, workspace_id, execution_id, execution_item_id,
            capture_run_id, idempotency_key, event_type, provider_id, requested_model, usage)
        SELECT gen_random_uuid(), i.organization_id, i.workspace_id, i.execution_id, i.id,
          ?, 'capture-attempt:' || ? || ':' || ?, 'COMMITTED', i.target_snapshot->>'provider',
          i.target_snapshot->>'requestedModel',
          jsonb_build_object('committed_capture_calls',1, 'provider_usage', ?::jsonb)
        FROM public.probe_requests r
        JOIN app.execution_items i ON r.idempotency_key = 'execution:' || i.execution_id || ':item:' || i.id || ':capture-v1'
        WHERE r.id = ?
        ON CONFLICT (organization_id,idempotency_key) DO NOTHING
        """, runId, job.id().toString(), job.attemptNumber(), providerUsageJson, job.requestId());
  }

  @Scheduled(fixedDelayString = "${application.usage.reconcile-ms:30000}")
  @Transactional
  public void releaseUnused() {
    // Lock organizations in the same order as reservation; do not release an in-flight attempt.
    jdbc.queryForList("SELECT id FROM app.organizations ORDER BY id FOR UPDATE", UUID.class);
    jdbc.update("""
        INSERT INTO app.usage_ledger(id, organization_id, workspace_id, execution_id, execution_item_id,
            idempotency_key, event_type, provider_id, requested_model, usage)
        SELECT gen_random_uuid(), reserved.organization_id, reserved.workspace_id, reserved.execution_id,
          reserved.execution_item_id, 'release:' || reserved.execution_item_id, 'RELEASED',
          reserved.provider_id, reserved.requested_model,
          jsonb_build_object('released_capture_calls', GREATEST(0,
            (reserved.usage->>'reserved_capture_calls')::integer - COALESCE(attempts.count,0)),
            'basis','unstarted_attempts_only')
        FROM app.usage_ledger reserved
        JOIN app.executions e ON e.id = reserved.execution_id
        JOIN app.execution_items i ON i.id = reserved.execution_item_id
        LEFT JOIN public.probe_requests r ON r.idempotency_key = 'execution:' || i.execution_id || ':item:' || i.id || ':capture-v1'
        LEFT JOIN LATERAL (SELECT count(*)::integer AS count FROM public.execution_attempts a
          JOIN public.probe_jobs j ON j.id = a.job_id WHERE j.request_id = r.id) attempts ON true
        WHERE reserved.event_type = 'RESERVED'
          AND (i.selected_run_id IS NOT NULL OR e.status IN ('FAILED','PARTIAL_FAILED','COMPLETED','CANCELLED'))
          AND NOT EXISTS (SELECT 1 FROM public.probe_jobs j WHERE j.request_id = r.id
            AND j.state NOT IN ('COMPLETED','FAILED','CANCELLED'))
        ON CONFLICT (organization_id,idempotency_key) DO NOTHING
        """);
  }
}
