package dev.agentvisibility.provider.application;

import dev.agentvisibility.probe.domain.ProbeSpecification.Protocol;
import dev.agentvisibility.probe.domain.ProbeSpecification.Snapshot;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.net.URI;
import java.util.Map;

public interface ProviderAdapter {
  enum Authentication {
    BEARER,
    GOOGLE_API_KEY
  }

  record PreparedRequest(
      URI endpoint,
      byte[] body,
      Map<String, String> headers,
      String adapterVersion,
      Authentication authentication) {}

  record ResponseMetadata(
      String reportedModel,
      String providerStatus,
      String requestId,
      String usageJson,
      boolean valid,
      boolean completed) {}

  boolean supports(ExecutionTarget target);

  default void validate(ExecutionTarget target, Protocol protocol) {}

  PreparedRequest prepare(Snapshot snapshot);

  ResponseMetadata inspect(byte[] body, Map<String, String> headers);
}
