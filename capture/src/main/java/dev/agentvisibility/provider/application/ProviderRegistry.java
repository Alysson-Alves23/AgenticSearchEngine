package dev.agentvisibility.provider.application;

import dev.agentvisibility.provider.domain.ExecutionTarget;
import dev.agentvisibility.shared.ApiException;
import java.util.List;
import org.springframework.stereotype.Component;

@Component
public class ProviderRegistry {
  private final List<ProviderAdapter> adapters;

  public ProviderRegistry(List<ProviderAdapter> adapters) {
    this.adapters = List.copyOf(adapters);
  }

  public ProviderAdapter resolve(ExecutionTarget target) {
    return adapters.stream()
        .filter(a -> a.supports(target))
        .findFirst()
        .orElseThrow(
            () ->
                ApiException.invalid(
                    "targets", "No adapter implemented for this provider/surface"));
  }

  public boolean supports(ExecutionTarget target) {
    return adapters.stream().anyMatch(adapter -> adapter.supports(target));
  }
}
