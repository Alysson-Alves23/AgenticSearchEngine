export class ProductApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

type ProblemResponse = {
  detail?: string;
  message?: string;
  errors?: Array<{field?: string; message?: string}>;
};

export async function api<T>(path: string, method = "GET", body?: unknown, key?: string): Promise<T> {
  const headers: Record<string,string> = { "X-Request-ID": crypto.randomUUID() };
  if (method !== "GET") {
    const csrf = await fetch("/api/v1/auth/csrf", {credentials:"same-origin", cache:"no-store"});
    if (!csrf.ok) throw new ProductApiError(csrf.status, "Não foi possível iniciar uma sessão segura.");
    const token: {token:string; headerName:string} = await csrf.json();
    headers[token.headerName] = token.token; headers["Content-Type"] = "application/json";
  }
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch(`/api/v1${path}`, {method, headers, credentials:"same-origin", cache:"no-store", body:body === undefined ? undefined : JSON.stringify(body)});
  if (!response.ok) {
    const problem = await response.json().catch(() => ({})) as ProblemResponse;
    const fieldErrors = problem.errors?.filter((error) => error.message).map((error) => error.field ? `${error.field}: ${error.message}` : error.message).join("; ");
    const message = fieldErrors
      ? `${problem.detail || problem.message || "Invalid request"}: ${fieldErrors}`
      : problem.detail || problem.message || `Serviço indisponível (${response.status}).`;
    throw new ProductApiError(response.status, message);
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}
