package dev.agentvisibility.workflow.infrastructure;

import dev.agentvisibility.workflow.application.ApplicationExecutionOrchestrator;
import dev.agentvisibility.workflow.application.ExecutionOrchestratorSettings;
import dev.agentvisibility.workflow.application.ExecutionOrchestrationPolicy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class ApplicationExecutionWorker {
  private static final Logger LOG = LoggerFactory.getLogger(ApplicationExecutionWorker.class);
  private final ApplicationExecutionOrchestrator orchestrator;
  private final ExecutionOrchestratorSettings settings;

  public ApplicationExecutionWorker(
      ApplicationExecutionOrchestrator orchestrator,
      ExecutionOrchestratorSettings settings) {
    this.orchestrator = orchestrator;
    this.settings = settings;
  }

  @Scheduled(fixedDelayString = "${application.execution-orchestrator.poll-ms:1000}")
  public void poll() {
    if (!settings.enabled()) return;
    ExecutionOrchestrationPolicy policy =
        new ExecutionOrchestrationPolicy(
            settings.analysisMaxAttempts(),
            settings.initialRetryDelay(),
            settings.maxRetryDelay(), settings.maxAttempts(), settings.leaseDuration());
    try {
      for (int step = 0; step < settings.stepsPerPoll(); step++) {
        if (!orchestrator.advanceOne(policy)) break;
      }
    } catch (RuntimeException failure) {
      LOG.atWarn()
          .addKeyValue("exception_type", failure.getClass().getSimpleName())
          .log("Application execution orchestration unavailable");
    }
  }
}
