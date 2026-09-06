package dev.agentvisibility.shared;

public class ApiException extends RuntimeException {
  private final int status;
  private final String field;

  public ApiException(int status, String field, String message) {
    super(message);
    this.status = status;
    this.field = field;
  }

  public int status() {
    return status;
  }

  public String field() {
    return field;
  }

  public static ApiException missing(String resource) {
    return new ApiException(404, resource, "Resource not found");
  }

  public static ApiException invalid(String field, String message) {
    return new ApiException(400, field, message);
  }
}
