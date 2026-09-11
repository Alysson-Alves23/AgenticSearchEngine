package dev.agentvisibility.identity.api;

import dev.agentvisibility.identity.application.AuthenticatedPrincipal;
import dev.agentvisibility.identity.application.IdentityService;
import dev.agentvisibility.shared.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.http.HttpStatus;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.session.SessionAuthenticationStrategy;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/auth")
public class AuthController {
  public record RegisterInput(
      @NotBlank @Email @Size(max = 320) String email,
      @NotBlank @Size(min = 12, max = 72) String password,
      @NotBlank @Size(max = 100) String displayName,
      @NotBlank @Size(max = 200) String organizationName) {}

  public record LoginInput(
      @NotBlank @Email @Size(max = 320) String email,
      @NotBlank @Size(max = 72) String password) {}

  public record CsrfResponse(String token, String headerName) {}

  private final IdentityService identities;
  private final AuthenticationManager authenticationManager;
  private final SecurityContextRepository contexts;
  private final SessionAuthenticationStrategy sessions;

  public AuthController(
      IdentityService identities,
      AuthenticationManager authenticationManager,
      SecurityContextRepository contexts,
      SessionAuthenticationStrategy sessions) {
    this.identities = identities;
    this.authenticationManager = authenticationManager;
    this.contexts = contexts;
    this.sessions = sessions;
  }

  @GetMapping("/csrf")
  public CsrfResponse csrf(CsrfToken token) {
    return new CsrfResponse(token.getToken(), token.getHeaderName());
  }

  @PostMapping("/register")
  @ResponseStatus(HttpStatus.CREATED)
  public IdentityService.Profile register(
      @Valid @RequestBody RegisterInput input,
      HttpServletRequest request,
      HttpServletResponse response) {
    identities.register(
        input.email(), input.password(), input.displayName(), input.organizationName());
    Authentication authentication = authenticate(input.email(), input.password());
    establish(authentication, request, response);
    return identities.profile(((AuthenticatedPrincipal) authentication.getPrincipal()).userId());
  }

  @PostMapping("/login")
  public IdentityService.Profile login(
      @Valid @RequestBody LoginInput input,
      HttpServletRequest request,
      HttpServletResponse response) {
    Authentication authentication = authenticate(input.email(), input.password());
    establish(authentication, request, response);
    return identities.profile(((AuthenticatedPrincipal) authentication.getPrincipal()).userId());
  }

  @GetMapping("/me")
  public IdentityService.Profile me(@AuthenticationPrincipal AuthenticatedPrincipal principal) {
    return identities.profile(principal.userId());
  }

  private Authentication authenticate(String email, String password) {
    try {
      return authenticationManager.authenticate(
          UsernamePasswordAuthenticationToken.unauthenticated(email, password));
    } catch (AuthenticationException error) {
      throw new ApiException(401, "credentials", "Invalid email or password");
    }
  }

  private void establish(
      Authentication authentication,
      HttpServletRequest request,
      HttpServletResponse response) {
    sessions.onAuthentication(authentication, request, response);
    var context = SecurityContextHolder.createEmptyContext();
    context.setAuthentication(authentication);
    SecurityContextHolder.setContext(context);
    contexts.saveContext(context, request, response);
  }
}
