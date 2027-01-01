// The one API client. Every request of the app goes through it:
// - same origin, /api/v1 (the Vite server proxies /api to the backend);
// - bearer token from memory, X-CSRF-Guard on /auth requests;
// - filters flattened (see query.ts);
// - on 401 AUTH_TOKEN_EXPIRED: one shared refresh, then the request is sent once more. The server
//   refused it before doing anything, so this is safe for a POST too. Nothing else is repeated;
// - every failure becomes an ApiError.
import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { ApiError, errorFromBody } from "./errors";
import { flattenQuery } from "./query";
import { API_BASE, getAccessToken, markEnded, refreshSession } from "./session";

const TIMEOUT_MS = 30_000;

function withAuth(request: Request): Request {
  const headers = new Headers(request.headers);
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const path = new URL(request.url).pathname;
  if (path.startsWith(`${API_BASE}/auth/`) && request.method !== "GET") headers.set("X-CSRF-Guard", "1");
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const signal = request.signal ? AbortSignal.any([request.signal, timeout]) : timeout;
  return new Request(request, { headers, signal, credentials: "same-origin" });
}

async function send(request: Request): Promise<Response> {
  const unconfirmed = request.method !== "GET" && request.method !== "HEAD";
  try {
    return await fetch(withAuth(request));
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError" && request.signal?.aborted) throw error;
    const timeout = error instanceof DOMException && error.name === "TimeoutError";
    throw new ApiError({ kind: timeout ? "timeout" : "offline", unconfirmed });
  }
}

async function errorCode(response: Response): Promise<string | null> {
  const body = (await response.clone().json().catch(() => null)) as { error?: { code?: string } } | null;
  return body?.error?.code ?? null;
}

export async function authFetch(request: Request): Promise<Response> {
  const spare = request.clone();
  const response = await send(request);
  if (response.status !== 401) return response;
  const code = await errorCode(response);
  if (code === "AUTH_TOKEN_EXPIRED") {
    await refreshSession(); // a refused refresh ends the session and throws
    const again = await send(spare);
    if (again.status === 401) markEnded();
    return again;
  }
  markEnded();
  return response;
}

export const api = createClient<paths>({
  baseUrl: globalThis.location?.origin ?? "http://localhost",
  fetch: authFetch,
  querySerializer: (query) => flattenQuery(query as Record<string, unknown>),
});

type Result<D> = { data?: D; error?: unknown; response: Response };

/** The response data, or an ApiError. */
export async function unwrap<D>(call: Promise<Result<D>>): Promise<D> {
  const result = await call;
  if (result.response.ok) return result.data as D;
  throw errorFromBody(result.response.status, result.error, result.response.headers);
}
