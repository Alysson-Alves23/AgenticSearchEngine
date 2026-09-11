package dev.agentvisibility.identity.application;

import java.io.Serial;
import java.io.Serializable;
import java.security.Principal;
import java.util.UUID;

public record AuthenticatedPrincipal(UUID userId, String email) implements Principal, Serializable {
  @Serial private static final long serialVersionUID = 1L;

  @Override
  public String getName() {
    return userId.toString();
  }
}
