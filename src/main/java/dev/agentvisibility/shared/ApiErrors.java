package dev.agentvisibility.shared;

import com.fasterxml.jackson.databind.JsonMappingException;
import jakarta.validation.ConstraintViolationException;
import java.util.*;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.*;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

@RestControllerAdvice
@Order(Ordered.HIGHEST_PRECEDENCE)
public class ApiErrors {
  @ExceptionHandler(ApiException.class)
  ProblemDetail api(ApiException ex) {
    return problem(
        ex.status(),
        ex.getMessage(),
        List.of(Map.of("field", ex.field(), "message", ex.getMessage())));
  }

  @ExceptionHandler(MethodArgumentNotValidException.class)
  ProblemDetail validation(MethodArgumentNotValidException ex) {
    return problem(
        400,
        "Invalid request",
        ex.getBindingResult().getFieldErrors().stream()
            .map(
                e ->
                    Map.of(
                        "field",
                        e.getField(),
                        "message",
                        Objects.toString(e.getDefaultMessage(), "Invalid value")))
            .toList());
  }

  @ExceptionHandler(HttpMessageNotReadableException.class)
  ProblemDetail malformed(HttpMessageNotReadableException ex) {
    String field = "body";
    if (ex.getCause() instanceof JsonMappingException mapping && !mapping.getPath().isEmpty()) {
      field =
          mapping.getPath().stream()
              .map(
                  reference ->
                      reference.getFieldName() == null
                          ? "[" + reference.getIndex() + "]"
                          : reference.getFieldName())
              .collect(java.util.stream.Collectors.joining("."));
    }
    return problem(
        400, "Malformed request", List.of(Map.of("field", field, "message", "Invalid JSON value")));
  }

  @ExceptionHandler(MethodArgumentTypeMismatchException.class)
  ProblemDetail parameter(MethodArgumentTypeMismatchException ex) {
    return problem(
        400,
        "Invalid parameter",
        List.of(Map.of("field", ex.getName(), "message", "Invalid parameter format")));
  }

  @ExceptionHandler(ConstraintViolationException.class)
  ProblemDetail constraint(ConstraintViolationException ex) {
    return problem(
        400,
        "Invalid parameter",
        ex.getConstraintViolations().stream()
            .map(v -> Map.of("field", v.getPropertyPath().toString(), "message", v.getMessage()))
            .toList());
  }

  @ExceptionHandler(DataIntegrityViolationException.class)
  ProblemDetail conflict(DataIntegrityViolationException ex) {
    return problem(409, "Resource conflicts with existing data", List.of());
  }

  private ProblemDetail problem(int status, String detail, Object errors) {
    ProblemDetail result = ProblemDetail.forStatusAndDetail(HttpStatusCode.valueOf(status), detail);
    result.setProperty("errors", errors);
    return result;
  }
}
