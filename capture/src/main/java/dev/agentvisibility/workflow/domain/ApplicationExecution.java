package dev.agentvisibility.workflow.domain;

import java.time.Instant;
import java.util.UUID;

public record ApplicationExecution(
    UUID id,
    UUID organizationId,
    UUID workspaceId,
    UUID createdByUserId,
    String idempotencyKey,
    String requestSha256,
    ExecutionState status,
    String configurationJson,
    String canonicalConfiguration,
    String configurationSha256,
    int repetitions,
    int logicalSamples,
    Instant createdAt) {}
