package dev.agentvisibility.provider.application;

import dev.agentvisibility.probe.domain.ProbeSpecification.Snapshot;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.net.URI;
import java.util.Map;

public interface ProviderAdapter {
  record PreparedRequest(
      URI endpoint, byte[] body, Map<String, String> headers, String adapterVersion) {}

  record ResponseMetadata(
      String reportedModel,
      String providerStatus,
      String requestId,
      String usageJson,
      boolean valid) {}

  boolean supports(ExecutionTarget target);

  PreparedRequest prepare(Snapshot snapshot);

  ResponseMetadata inspect(byte[] body, Map<String, String> headers);
}
