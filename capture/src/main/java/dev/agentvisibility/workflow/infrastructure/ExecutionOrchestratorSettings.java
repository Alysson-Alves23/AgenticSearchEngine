package dev.agentvisibility.workflow.infrastructure;

import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("application.execution-orchestrator")
public record ExecutionOrchestratorSettings(
    boolean enabled,
    @Min(1) @Max(100) int stepsPerPoll,
    @Min(1) @Max(20) int analysisMaxAttempts,
    @NotNull Duration initialRetryDelay,
    @NotNull Duration maxRetryDelay,
    @Min(1) @Max(100) int maxAttempts,
    @NotNull Duration leaseDuration) {

  @AssertTrue(message = "Execution orchestrator retry delays are invalid")
  public boolean areRetryDelaysValid() {
    return leaseDuration != null && !leaseDuration.isNegative() && !leaseDuration.isZero()
        && initialRetryDelay != null
        && !initialRetryDelay.isNegative()
        && !initialRetryDelay.isZero()
        && maxRetryDelay != null
        && maxRetryDelay.compareTo(initialRetryDelay) >= 0;
  }
}
