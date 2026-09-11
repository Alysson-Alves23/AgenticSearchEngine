package dev.agentvisibility.identity.infrastructure;

import dev.agentvisibility.identity.application.IdentityRepository;
import dev.agentvisibility.identity.domain.OrganizationRole;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

@Repository
public class JdbcIdentityRepository implements IdentityRepository {
  private final JdbcTemplate jdbc;
  private final RowMapper<StoredUser> userMapper =
      (result, row) ->
          new StoredUser(
              result.getObject("id", UUID.class),
              result.getString("email"),
              result.getString("normalized_email"),
              result.getString("password_hash"),
              result.getString("display_name"),
              "ACTIVE".equals(result.getString("state")),
              result.getTimestamp("created_at").toInstant());

  public JdbcIdentityRepository(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  @Override
  public void createOwner(NewIdentity identity) {
    jdbc.update(
        """
        INSERT INTO app.users (
          id, email, normalized_email, password_hash, display_name
        ) VALUES (?, ?, ?, ?, ?)
        """,
        identity.userId(),
        identity.email(),
        identity.normalizedEmail(),
        identity.passwordHash(),
        identity.displayName());
    jdbc.update(
        """
        INSERT INTO app.organizations (id, name, slug, created_by_user_id)
        VALUES (?, ?, ?, ?)
        """,
        identity.organizationId(),
        identity.organizationName(),
        identity.organizationSlug(),
        identity.userId());
    jdbc.update(
        """
        INSERT INTO app.organization_memberships (organization_id, user_id, role)
        VALUES (?, ?, 'OWNER')
        """,
        identity.organizationId(),
        identity.userId());
  }

  @Override
  public Optional<StoredUser> findByNormalizedEmail(String normalizedEmail) {
    return jdbc
        .query(
            """
            SELECT id, email, normalized_email, password_hash, display_name, state, created_at
            FROM app.users
            WHERE normalized_email = ?
            """,
            userMapper,
            normalizedEmail)
        .stream()
        .findFirst();
  }

  @Override
  public Optional<StoredUser> findUser(UUID userId) {
    return jdbc
        .query(
            """
            SELECT id, email, normalized_email, password_hash, display_name, state, created_at
            FROM app.users
            WHERE id = ?
            """,
            userMapper,
            userId)
        .stream()
        .findFirst();
  }

  @Override
  public List<Membership> memberships(UUID userId) {
    return jdbc.query(
        """
        SELECT o.id, o.name, o.slug, m.role
        FROM app.organization_memberships m
        JOIN app.organizations o ON o.id = m.organization_id
        WHERE m.user_id = ? AND m.state = 'ACTIVE' AND o.state = 'ACTIVE'
        ORDER BY o.created_at, o.id
        """,
        (result, row) ->
            new Membership(
                result.getObject("id", UUID.class),
                result.getString("name"),
                result.getString("slug"),
                OrganizationRole.valueOf(result.getString("role"))),
        userId);
  }
}
