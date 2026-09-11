package dev.agentvisibility.identity.application;

import dev.agentvisibility.shared.ApiException;
import dev.agentvisibility.shared.Ids;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class IdentityService {
  public record LoginIdentity(UUID userId, String email) {}

  public record Profile(
      UUID userId,
      String email,
      String displayName,
      List<IdentityRepository.Membership> memberships) {}

  private final IdentityRepository repository;
  private final PasswordHasher passwords;

  public IdentityService(IdentityRepository repository, PasswordHasher passwords) {
    this.repository = repository;
    this.passwords = passwords;
  }

  @Transactional
  public Profile register(
      String email, String rawPassword, String displayName, String organizationName) {
    String normalizedEmail = normalizeEmail(email);
    requirePassword(rawPassword);
    String cleanDisplayName = required(displayName, "displayName", 100);
    String cleanOrganizationName = required(organizationName, "organizationName", 200);
    UUID userId = Ids.next();
    UUID organizationId = Ids.next();
    repository.createOwner(
        new IdentityRepository.NewIdentity(
            userId,
            email.strip(),
            normalizedEmail,
            passwords.hash(rawPassword),
            cleanDisplayName,
            organizationId,
            cleanOrganizationName,
            organizationSlug(cleanOrganizationName, organizationId)));
    return profile(userId);
  }

  @Transactional(readOnly = true)
  public LoginIdentity authenticate(String email, String rawPassword) {
    String normalizedEmail;
    try {
      normalizedEmail = normalizeEmail(email);
    } catch (ApiException ignored) {
      throw new InvalidCredentialsException();
    }
    IdentityRepository.StoredUser user =
        repository
            .findByNormalizedEmail(normalizedEmail)
            .filter(IdentityRepository.StoredUser::active)
            .orElseThrow(InvalidCredentialsException::new);
    if (rawPassword == null || !passwords.matches(rawPassword, user.passwordHash())) {
      throw new InvalidCredentialsException();
    }
    return new LoginIdentity(user.id(), user.email());
  }

  @Transactional(readOnly = true)
  public Profile profile(UUID userId) {
    IdentityRepository.StoredUser user =
        repository.findUser(userId).orElseThrow(() -> ApiException.missing("user"));
    return new Profile(user.id(), user.email(), user.displayName(), repository.memberships(userId));
  }

  private static String normalizeEmail(String email) {
    String value = required(email, "email", 320).toLowerCase(Locale.ROOT);
    if (!value.matches("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$")) {
      throw ApiException.invalid("email", "Invalid email address");
    }
    return value;
  }

  private static void requirePassword(String password) {
    if (password == null || password.length() < 12) {
      throw ApiException.invalid("password", "Password must contain at least 12 characters");
    }
    if (password.getBytes(StandardCharsets.UTF_8).length > 72) {
      throw ApiException.invalid("password", "Password must contain at most 72 UTF-8 bytes");
    }
  }

  private static String required(String value, String field, int maximumLength) {
    if (value == null || value.isBlank()) {
      throw ApiException.invalid(field, "Value is required");
    }
    String clean = value.strip();
    if (clean.length() > maximumLength) {
      throw ApiException.invalid(field, "Value is too long");
    }
    return clean;
  }

  private static String organizationSlug(String name, UUID organizationId) {
    String base =
        name.toLowerCase(Locale.ROOT)
            .replaceAll("[^a-z0-9]+", "-")
            .replaceAll("(^-+|-+$)", "");
    if (base.isBlank()) {
      base = "organization";
    }
    if (base.length() > 80) {
      base = base.substring(0, 80).replaceAll("-+$", "");
    }
    return base + "-" + organizationId.toString().substring(0, 8);
  }
}
