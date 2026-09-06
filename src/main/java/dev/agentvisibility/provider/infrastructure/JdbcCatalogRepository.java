package dev.agentvisibility.provider.infrastructure;

import dev.agentvisibility.provider.application.CatalogRepository;
import dev.agentvisibility.provider.domain.ExecutionTarget;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcCatalogRepository implements CatalogRepository {
  private final JdbcTemplate jdbc;

  public JdbcCatalogRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  public List<Provider> providers() {
    return jdbc.query(
        "SELECT * FROM providers ORDER BY id",
        (r, n) -> new Provider(r.getString("id"), r.getBoolean("active")));
  }

  public List<Surface> surfaces() {
    return jdbc.query(
        "SELECT * FROM surfaces ORDER BY provider_id,id",
        (r, n) ->
            new Surface(r.getString("provider_id"), r.getString("id"), r.getBoolean("active")));
  }

  public List<Model> models() {
    return jdbc.query(
        "SELECT * FROM models ORDER BY provider_id,surface_id,id",
        (r, n) ->
            new Model(
                r.getString("provider_id"),
                r.getString("surface_id"),
                r.getString("id"),
                r.getBoolean("active"),
                r.getBoolean("web_search_supported")));
  }

  public void save(Provider v) {
    jdbc.update(
        "INSERT INTO providers(id,active) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET"
            + " active=excluded.active",
        v.id(),
        v.active());
  }

  public void save(Surface v) {
    jdbc.update(
        "INSERT INTO surfaces(provider_id,id,active) VALUES (?,?,?) ON CONFLICT(provider_id,id) DO"
            + " UPDATE SET active=excluded.active",
        v.provider(),
        v.id(),
        v.active());
  }

  public void save(Model v) {
    jdbc.update(
        "INSERT INTO models(provider_id,surface_id,id,active,web_search_supported) VALUES"
            + " (?,?,?,?,?) ON CONFLICT(provider_id,surface_id,id) DO UPDATE SET"
            + " active=excluded.active,web_search_supported=excluded.web_search_supported",
        v.provider(),
        v.surface(),
        v.id(),
        v.active(),
        v.webSearchSupported());
  }

  public Optional<TargetAvailability> availability(ExecutionTarget t) {
    return jdbc
        .query(
            """
            SELECT p.active AND s.active AND m.active AS active,m.web_search_supported
            FROM models m JOIN surfaces s ON s.provider_id=m.provider_id AND s.id=m.surface_id
            JOIN providers p ON p.id=m.provider_id
            WHERE m.provider_id=? AND m.surface_id=? AND m.id=? FOR SHARE OF p,s,m
            """,
            (r, n) ->
                new TargetAvailability(
                    r.getBoolean("active"), r.getBoolean("web_search_supported")),
            t.provider(),
            t.surface(),
            t.model())
        .stream()
        .findFirst();
  }
}
