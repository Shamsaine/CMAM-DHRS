// Every failure becomes one ApiError with a kind, the server's code and message, and the request id.
// Errors never carry form values.

export type ErrorKind =
  | "offline"
  | "timeout"
  | "unauthorised"
  | "forbidden"
  | "not_found"
  | "conflict"
  | "invalid"
  | "rate_limited"
  | "server";

export interface ValidationIssue {
  location: (string | number)[];
  type: string;
}

export class ApiError extends Error {
  readonly kind: ErrorKind;
  readonly status: number;
  readonly code: string | null;
  readonly serverMessage: string | null;
  readonly details: Record<string, unknown>;
  readonly requestId: string | null;
  readonly retryAfterSeconds: number | null;
  /** True when a POST or PATCH may have reached the server: the result is unknown. */
  readonly unconfirmed: boolean;

  constructor(init: {
    kind: ErrorKind;
    status?: number;
    code?: string | null;
    serverMessage?: string | null;
    details?: Record<string, unknown>;
    requestId?: string | null;
    retryAfterSeconds?: number | null;
    unconfirmed?: boolean;
  }) {
    super(init.code ?? init.kind);
    this.name = "ApiError";
    this.kind = init.kind;
    this.status = init.status ?? 0;
    this.code = init.code ?? null;
    this.serverMessage = init.serverMessage ?? null;
    this.details = init.details ?? {};
    this.requestId = init.requestId ?? null;
    this.retryAfterSeconds = init.retryAfterSeconds ?? null;
    this.unconfirmed = init.unconfirmed ?? false;
  }

  get issues(): ValidationIssue[] {
    const issues = this.details.issues;
    return Array.isArray(issues) ? (issues as ValidationIssue[]) : [];
  }
}

export function kindForStatus(status: number): ErrorKind {
  if (status === 401) return "unauthorised";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 400 || status === 422) return "invalid";
  if (status === 429) return "rate_limited";
  return "server";
}

interface ErrorBody {
  error?: { code?: unknown; message?: unknown; details?: unknown; request_id?: unknown };
}

export function errorFromBody(status: number, body: unknown, headers?: Headers): ApiError {
  const error = (body as ErrorBody | null)?.error;
  const retryAfter = headers?.get("Retry-After");
  return new ApiError({
    kind: kindForStatus(status),
    status,
    code: typeof error?.code === "string" ? error.code : null,
    serverMessage: typeof error?.message === "string" ? error.message : null,
    details:
      error?.details && typeof error.details === "object" ? (error.details as Record<string, unknown>) : {},
    requestId:
      typeof error?.request_id === "string" ? error.request_id : (headers?.get("X-Request-ID") ?? null),
    retryAfterSeconds: retryAfter && /^\d+$/.test(retryAfter) ? Number(retryAfter) : null,
  });
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

export function asApiError(value: unknown): ApiError {
  return isApiError(value) ? value : new ApiError({ kind: "server" });
}
