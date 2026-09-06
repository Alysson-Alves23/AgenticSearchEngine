package dev.agentvisibility.provider.application;

import dev.agentvisibility.shared.ApiException;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class CatalogService {
  private final CatalogRepository repository;

  public CatalogService(CatalogRepository repository) {
    this.repository = repository;
  }

  public List<CatalogRepository.Provider> providers() {
    return repository.providers();
  }

  public List<CatalogRepository.Surface> surfaces() {
    return repository.surfaces();
  }

  public List<CatalogRepository.Model> models() {
    return repository.models();
  }

  public void save(CatalogRepository.Provider value) {
    identifier(value.id());
    repository.save(value);
  }

  public void save(CatalogRepository.Surface value) {
    identifier(value.provider());
    identifier(value.id());
    repository.save(value);
  }

  public void save(CatalogRepository.Model value) {
    identifier(value.provider());
    identifier(value.surface());
    identifier(value.id());
    repository.save(value);
  }

  private void identifier(String id) {
    if (id == null || !id.matches("[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,199}"))
      throw ApiException.invalid("id", "Invalid catalog identifier");
  }
}
