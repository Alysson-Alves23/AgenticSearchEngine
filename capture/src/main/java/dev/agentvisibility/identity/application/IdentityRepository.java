package dev.agentvisibility.identity.application;

import dev.agentvisibility.identity.domain.OrganizationRole;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface IdentityRepository {
  record NewIdentity(
      UUID userId,
      String email,
      String normalizedEmail,
      String passwordHash,
      String displayName,
      UUID organizationId,
      String organizationName,
      String organizationSlug) {}

  record StoredUser(
      UUID id,
      String email,
      String normalizedEmail,
      String passwordHash,
      String displayName,
      boolean active,
      Instant createdAt) {}

  record Membership(
      UUID organizationId,
      String organizationName,
      String organizationSlug,
      OrganizationRole role) {}

  void createOwner(NewIdentity identity);

  Optional<StoredUser> findByNormalizedEmail(String normalizedEmail);

  Optional<StoredUser> findUser(UUID userId);

  List<Membership> memberships(UUID userId);
}
