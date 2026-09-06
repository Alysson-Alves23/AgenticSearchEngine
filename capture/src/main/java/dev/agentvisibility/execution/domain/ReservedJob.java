package dev.agentvisibility.execution.domain;

import java.util.UUID;

public record ReservedJob(
    UUID id,
    UUID requestId,
    UUID token,
    String workerId,
    String snapshot,
    String credentialProfileId,
    int attemptNumber,
    int maxAttempts,
    int timeoutSeconds,
    int replicateIndex) {}
