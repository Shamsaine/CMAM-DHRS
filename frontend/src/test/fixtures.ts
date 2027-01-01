// Invented people only.
export const account = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "demo.admin@example.test",
  status: "active" as const,
  activated_at: "2026-12-01T08:00:00.123456Z",
  last_login_at: null,
};

export const otherAccount = { ...account, id: "00000000-0000-4000-8000-000000000002", email: "other.admin@example.test" };

export function tokens(token = "token-1", user = account) {
  return { access_token: token, token_type: "bearer", expires_in: 900, user };
}

export function errorBody(code: string, message = "Refused.", details: Record<string, unknown> = {}) {
  return { error: { code, message, details, request_id: "req-test-1" } };
}
