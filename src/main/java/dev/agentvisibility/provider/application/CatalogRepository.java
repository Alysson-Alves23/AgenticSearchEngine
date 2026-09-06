package dev.agentvisibility.provider.application;

import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.util.*;

public interface CatalogRepository {
  record Provider(String id, boolean active) {}

  record Surface(String provider, String id, boolean active) {}

  record Model(
      String provider, String surface, String id, boolean active, boolean webSearchSupported) {}

  record TargetAvailability(boolean active, boolean webSearchSupported) {}

  List<Provider> providers();

  List<Surface> surfaces();

  List<Model> models();

  void save(Provider provider);

  void save(Surface surface);

  void save(Model model);

  Optional<TargetAvailability> availability(ExecutionTarget target);
}
