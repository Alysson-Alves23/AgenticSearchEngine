package dev.agentvisibility.analysis.infrastructure;

public class AnalysisClientException extends RuntimeException {
  public enum Kind {
    DISABLED,
    TIMEOUT,
    TRANSPORT,
    HTTP,
    INVALID_RESPONSE
  }

  private final Kind kind;
  private final Integer status;
  private final String errorCode;
  private final String requestId;

  public AnalysisClientException(
      Kind kind,
      String message,
      Integer status,
      String errorCode,
      String requestId,
      Throwable cause) {
    super(message, cause);
    this.kind = kind;
    this.status = status;
    this.errorCode = errorCode;
    this.requestId = requestId;
  }

  public Kind kind() {
    return kind;
  }

  public Integer status() {
    return status;
  }

  public String errorCode() {
    return errorCode;
  }

  public String requestId() {
    return requestId;
  }
}
