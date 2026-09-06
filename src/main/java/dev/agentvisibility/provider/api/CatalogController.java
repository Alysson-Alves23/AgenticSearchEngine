package dev.agentvisibility.provider.api;

import dev.agentvisibility.provider.application.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.util.List;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/catalog")
public class CatalogController {
  public record ProviderInput(@NotBlank String id, @NotNull Boolean active) {}

  public record SurfaceInput(
      @NotBlank String provider, @NotBlank String id, @NotNull Boolean active) {}

  public record ModelInput(
      @NotBlank String provider,
      @NotBlank String surface,
      @NotBlank String id,
      @NotNull Boolean active,
      @NotNull Boolean webSearchSupported) {}

  private final CatalogService service;

  public CatalogController(CatalogService service) {
    this.service = service;
  }

  @GetMapping("/providers")
  public List<CatalogRepository.Provider> providers() {
    return service.providers();
  }

  @GetMapping("/surfaces")
  public List<CatalogRepository.Surface> surfaces() {
    return service.surfaces();
  }

  @GetMapping("/models")
  public List<CatalogRepository.Model> models() {
    return service.models();
  }

  @PostMapping("/providers")
  public CatalogRepository.Provider save(@Valid @RequestBody ProviderInput input) {
    var value = new CatalogRepository.Provider(input.id(), input.active());
    service.save(value);
    return value;
  }

  @PostMapping("/surfaces")
  public CatalogRepository.Surface save(@Valid @RequestBody SurfaceInput input) {
    var value = new CatalogRepository.Surface(input.provider(), input.id(), input.active());
    service.save(value);
    return value;
  }

  @PostMapping("/models")
  public CatalogRepository.Model save(@Valid @RequestBody ModelInput input) {
    var value =
        new CatalogRepository.Model(
            input.provider(),
            input.surface(),
            input.id(),
            input.active(),
            input.webSearchSupported());
    service.save(value);
    return value;
  }
}
