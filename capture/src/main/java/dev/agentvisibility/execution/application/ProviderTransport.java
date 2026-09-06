package dev.agentvisibility.execution.application;

import dev.agentvisibility.execution.domain.TransportResult;
import dev.agentvisibility.provider.application.ProviderAdapter.PreparedRequest;

public interface ProviderTransport {
  TransportResult send(PreparedRequest request, String credential, int timeoutSeconds);
}
