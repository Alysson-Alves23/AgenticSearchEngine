package dev.agentvisibility.provider.domain;

public record ExecutionTarget(
    String provider, String surface, String model, String credentialProfileId) {}
