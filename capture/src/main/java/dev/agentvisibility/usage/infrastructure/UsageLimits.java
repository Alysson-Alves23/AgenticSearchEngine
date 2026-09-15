package dev.agentvisibility.usage.infrastructure;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Max;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("application.usage")
public record UsageLimits(@Min(1) @Max(1000) int maxLogicalSamples,
    @Min(1) int maxConcurrentExecutions, @Min(1) int dailyCaptureCalls,
    @Min(1) int monthlyCaptureCalls) {}
