package dev.agentvisibility.identity.infrastructure;

import dev.agentvisibility.identity.application.AuthenticatedPrincipal;
import dev.agentvisibility.identity.application.IdentityService;
import dev.agentvisibility.identity.application.InvalidCredentialsException;
import java.util.List;
import org.springframework.security.authentication.AuthenticationProvider;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.stereotype.Component;

@Component
public class ApplicationAuthenticationProvider implements AuthenticationProvider {
  private final IdentityService identities;

  public ApplicationAuthenticationProvider(IdentityService identities) {
    this.identities = identities;
  }

  @Override
  public Authentication authenticate(Authentication authentication) throws AuthenticationException {
    try {
      IdentityService.LoginIdentity identity =
          identities.authenticate(authentication.getName(), String.valueOf(authentication.getCredentials()));
      AuthenticatedPrincipal principal =
          new AuthenticatedPrincipal(identity.userId(), identity.email());
      return UsernamePasswordAuthenticationToken.authenticated(
          principal, null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
    } catch (InvalidCredentialsException error) {
      throw new BadCredentialsException("Invalid email or password", error);
    }
  }

  @Override
  public boolean supports(Class<?> authentication) {
    return UsernamePasswordAuthenticationToken.class.isAssignableFrom(authentication);
  }
}
