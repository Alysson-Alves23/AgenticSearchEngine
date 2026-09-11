package dev.agentvisibility.identity.infrastructure;

import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.ProviderManager;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.session.ChangeSessionIdAuthenticationStrategy;
import org.springframework.security.web.authentication.session.CompositeSessionAuthenticationStrategy;
import org.springframework.security.web.authentication.session.SessionAuthenticationStrategy;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CookieCsrfTokenRepository;
import org.springframework.security.web.csrf.CsrfAuthenticationStrategy;
import org.springframework.security.web.csrf.CsrfTokenRequestAttributeHandler;
import org.springframework.security.web.header.writers.ReferrerPolicyHeaderWriter;

@Configuration
public class SecurityConfiguration {
  @Bean
  AuthenticationManager authenticationManager(ApplicationAuthenticationProvider provider) {
    return new ProviderManager(provider);
  }

  @Bean
  SecurityContextRepository securityContextRepository() {
    return new HttpSessionSecurityContextRepository();
  }

  @Bean
  CookieCsrfTokenRepository csrfTokenRepository(
      @Value("${app.security.secure-cookies:false}") boolean secureCookies) {
    CookieCsrfTokenRepository repository = CookieCsrfTokenRepository.withHttpOnlyFalse();
    repository.setCookiePath("/");
    repository.setCookieCustomizer(cookie -> cookie.sameSite("Lax").secure(secureCookies));
    return repository;
  }

  @Bean
  SessionAuthenticationStrategy sessionAuthenticationStrategy(
      CookieCsrfTokenRepository csrfTokenRepository) {
    return new CompositeSessionAuthenticationStrategy(
        List.of(
            new ChangeSessionIdAuthenticationStrategy(),
            new CsrfAuthenticationStrategy(csrfTokenRepository)));
  }

  @Bean
  SecurityFilterChain securityFilterChain(
      HttpSecurity http,
      SecurityContextRepository contexts,
      CookieCsrfTokenRepository csrf,
      @Value("${app.security.legacy-capture-endpoints-enabled:false}")
          boolean legacyCaptureEndpointsEnabled)
      throws Exception {
    CsrfTokenRequestAttributeHandler csrfHandler = new CsrfTokenRequestAttributeHandler();
    csrfHandler.setCsrfRequestAttributeName(null);

    http.authorizeHttpRequests(
            requests -> {
              requests
                  .requestMatchers(
                      "/api/v1/auth/register",
                      "/api/v1/auth/login",
                      "/api/v1/auth/csrf",
                      "/actuator/health/**",
                      "/actuator/info",
                      "/openapi.yaml")
                  .permitAll();
              var legacyCapture =
                  requests.requestMatchers(
                      "/api/v1/catalog/**",
                      "/api/v1/queries/**",
                      "/api/v1/query-revisions/**",
                      "/api/v1/probes/**",
                      "/api/v1/jobs/**",
                      "/api/v1/runs/**",
                      "/api/v1/artifacts/**");
              if (legacyCaptureEndpointsEnabled) {
                legacyCapture.authenticated();
              } else {
                legacyCapture.hasAuthority("ROLE_CAPTURE_OPERATOR");
              }
              requests.anyRequest().authenticated();
            })
        .csrf(configurer -> configurer.csrfTokenRepository(csrf).csrfTokenRequestHandler(csrfHandler))
        .securityContext(configurer -> configurer.securityContextRepository(contexts))
        .sessionManagement(
            configurer -> configurer.sessionCreationPolicy(SessionCreationPolicy.IF_REQUIRED))
        .requestCache(configurer -> configurer.disable())
        .formLogin(configurer -> configurer.disable())
        .httpBasic(configurer -> configurer.disable())
        .exceptionHandling(
            errors ->
                errors
                    .authenticationEntryPoint(
                        (request, response, error) ->
                            writeProblem(response, 401, "Unauthorized", "Authentication required"))
                    .accessDeniedHandler(
                        (request, response, error) ->
                            writeProblem(response, 403, "Forbidden", "Request is not allowed")))
        .logout(
            logout ->
                logout
                    .logoutUrl("/api/v1/auth/logout")
                    .invalidateHttpSession(true)
                    .clearAuthentication(true)
                    .deleteCookies("ALLEAD_SESSION", "XSRF-TOKEN")
                    .logoutSuccessHandler((request, response, authentication) -> response.setStatus(204)))
        .headers(
            headers ->
                headers
                    .contentSecurityPolicy(policy -> policy.policyDirectives("default-src 'none'"))
                    .referrerPolicy(
                        policy ->
                            policy.policy(
                                ReferrerPolicyHeaderWriter.ReferrerPolicy.NO_REFERRER)));
    return http.build();
  }

  private static void writeProblem(
      HttpServletResponse response, int status, String title, String detail) throws IOException {
    response.setStatus(status);
    response.setContentType(MediaType.APPLICATION_PROBLEM_JSON_VALUE);
    response
        .getWriter()
        .write(
            "{\"type\":\"about:blank\",\"title\":\""
                + title
                + "\",\"status\":"
                + status
                + ",\"detail\":\""
                + detail
                + "\"}");
  }
}
