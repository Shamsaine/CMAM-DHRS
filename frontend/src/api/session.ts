// The sign-in session. The access token lives in this module's memory only: never in browser
// storage, a URL or a log. The refresh token is the server's HttpOnly cookie.
//
// Refresh rotates the cookie, and sending an old one revokes the whole session. So:
// - all callers in a tab share one running refresh (a module-level promise, which also keeps
//   React StrictMode from starting two);
// - across tabs, refresh runs inside a Web Lock, so the browser sends the newest cookie;
// - where Web Locks are missing (not a secure context), one tab still works.
import type { components } from "./schema";
import { ApiError, errorFromBody } from "./errors";

export type Account = components["schemas"]["AccountView"];
type TokenResponse = components["schemas"]["TokenResponse"];

export type SessionStatus =
  | "starting" // restoring the session on start
  | "unreachable" // the restore could not reach the server; the user may try again
  | "signed_out"
  | "signed_in"
  | "ended"; // the session ended while the user was working: sign-in dialog over the page

export interface SessionState {
  status: SessionStatus;
  account: Account | null;
  /** Why the user was signed out, for a message on the sign-in page. */
  notice: "elsewhere" | "other_account" | null;
}

export const API_BASE = "/api/v1";
const LOCK_NAME = "cmam-dhrs-session-refresh";
const CHANNEL_NAME = "cmam-dhrs-session";
const TIMEOUT_MS = 30_000;

let accessToken: string | null = null;
let state: SessionState = { status: "starting", account: null, notice: null };
let refreshing: Promise<void> | null = null;
let starting: Promise<void> | null = null;
const listeners = new Set<() => void>();
const clearers = new Set<() => void>();
let channel: BroadcastChannel | null = null;

function emit(next: Partial<SessionState>): void {
  state = { ...state, ...next };
  for (const listener of listeners) listener();
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getSession(): SessionState {
  return state;
}

export function getAccessToken(): string | null {
  return accessToken;
}

/** Register something to clear on sign-out (the query cache, in-memory stores). */
export function onClear(clear: () => void): () => void {
  clearers.add(clear);
  return () => clearers.delete(clear);
}

function clearEverything(): void {
  accessToken = null;
  for (const clear of clearers) clear();
}

function url(path: string): string {
  return `${globalThis.location.origin}${API_BASE}${path}`;
}

async function authPost(path: string, init: { body?: unknown; bearer?: boolean } = {}): Promise<Response> {
  const headers = new Headers({ "X-CSRF-Guard": "1" });
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  if (init.bearer && accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  try {
    return await fetch(url(path), {
      method: "POST",
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      credentials: "same-origin",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (error) {
    const timeout = error instanceof DOMException && error.name === "TimeoutError";
    throw new ApiError({ kind: timeout ? "timeout" : "offline" });
  }
}

async function failure(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  return errorFromBody(response.status, body, response.headers);
}

function accept(tokens: TokenResponse): void {
  accessToken = tokens.access_token;
  emit({ status: "signed_in", account: tokens.user, notice: null });
}

/** The session is over (refresh refused, or revoked). Keep the page; ask for sign-in again. */
export function markEnded(): void {
  accessToken = null;
  if (state.status === "signed_in" || state.status === "ended") emit({ status: "ended" });
  else emit({ status: "signed_out" });
}

async function doRefresh(): Promise<void> {
  const response = await authPost("/auth/refresh");
  if (response.ok) {
    const tokens = (await response.json()) as TokenResponse;
    if (state.account && state.account.id !== tokens.user.id) {
      // Another account signed in in another tab: nothing of this tab's data may stay.
      clearEverything();
      accept(tokens);
      emit({ notice: "other_account" });
      return;
    }
    accept(tokens);
    return;
  }
  const error = await failure(response);
  if (response.status === 401) markEnded();
  throw error;
}

/** One refresh at a time in this tab, and inside a Web Lock across tabs. */
export function refreshSession(): Promise<void> {
  if (!refreshing) {
    const locks = globalThis.navigator?.locks;
    const run = locks ? locks.request(LOCK_NAME, () => doRefresh()) : doRefresh();
    refreshing = Promise.resolve(run).finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

/** On start, refresh once to restore the session. StrictMode's second call gets the same promise. */
export function startSession(): Promise<void> {
  if (!starting) {
    listenAcrossTabs();
    starting = refreshSession().catch((error: unknown) => {
      if (error instanceof ApiError && error.kind !== "unauthorised") emit({ status: "unreachable" });
      else if (state.status === "starting") emit({ status: "signed_out" });
    });
  }
  return starting;
}

export function retryStart(): Promise<void> {
  starting = null;
  emit({ status: "starting" });
  return startSession();
}

/** Sign in. When a different account signs in after the session ended, nothing of the old one stays. */
export async function signIn(email: string, password: string): Promise<"same" | "other"> {
  const response = await authPost("/auth/login", { body: { email, password } });
  if (!response.ok) throw await failure(response);
  const tokens = (await response.json()) as TokenResponse;
  const previous = state.account;
  const other = previous !== null && previous.id !== tokens.user.id;
  if (other) clearEverything();
  accept(tokens);
  if (other) emit({ notice: "other_account" });
  return other ? "other" : "same";
}

function signedOutLocally(notice: SessionState["notice"]): void {
  clearEverything();
  emit({ status: "signed_out", account: null, notice });
}

/** Sign out here and in every open tab. The device is signed out even if the server is unreachable. */
export async function signOut(everywhere = false): Promise<boolean> {
  let reached: boolean;
  try {
    const response = await authPost(everywhere ? "/auth/logout-all" : "/auth/logout", { bearer: true });
    reached = response.ok || response.status === 401;
  } catch {
    reached = false;
  }
  channel?.postMessage({ type: "signed_out" });
  signedOutLocally(null);
  return reached;
}

function listenAcrossTabs(): void {
  if (channel || typeof BroadcastChannel === "undefined") return;
  channel = new BroadcastChannel(CHANNEL_NAME);
  channel.onmessage = (event: MessageEvent<{ type?: string }>) => {
    if (event.data?.type === "signed_out" && state.status !== "signed_out") signedOutLocally("elsewhere");
  };
}

/** Tests only: forget everything this module holds. */
export function resetSessionForTests(): void {
  accessToken = null;
  refreshing = null;
  starting = null;
  state = { status: "starting", account: null, notice: null };
  channel?.close();
  channel = null;
  listeners.clear();
  clearers.clear();
}
