package dev.agentvisibility.shared;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.UUID;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** Adds one bounded correlation id to every Java request and its structured log line. */
@Component
public final class RequestCorrelationFilter extends OncePerRequestFilter {
  private static final Logger LOG = LoggerFactory.getLogger(RequestCorrelationFilter.class);
  private static final Pattern SAFE_REQUEST_ID = Pattern.compile("[A-Za-z0-9._:-]{1,128}");
  private static final String HEADER = "X-Request-ID";

  @Override
  protected void doFilterInternal(
      HttpServletRequest request, HttpServletResponse response, FilterChain chain)
      throws ServletException, IOException {
    String requestId = safeRequestId(request.getHeader(HEADER));
    long started = System.nanoTime();
    response.setHeader(HEADER, requestId);
    MDC.put("request_id", requestId);
    try {
      chain.doFilter(request, response);
    } finally {
      LOG.atInfo()
          .addKeyValue("method", request.getMethod())
          .addKeyValue("path", request.getRequestURI())
          .addKeyValue("status_code", response.getStatus())
          .addKeyValue("duration_ms", (System.nanoTime() - started) / 1_000_000.0)
          .log("request_completed");
      MDC.remove("request_id");
    }
  }

  private static String safeRequestId(String supplied) {
    return supplied != null && SAFE_REQUEST_ID.matcher(supplied).matches()
        ? supplied
        : UUID.randomUUID().toString();
  }
}
