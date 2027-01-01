import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse, delay } from "msw";
import { describe, expect, it } from "vitest";
import { searchByName } from "../features/patients/api";
import { recordVisit } from "../features/otp/api";
import { renderApp, applyDefaults } from "../test/app";
import { account, errorBody, tokens } from "../test/fixtures";
import { API, server } from "../test/server";
import { getAccessToken, getSession, refreshSession, signIn, signOut, startSession } from "./session";
import { ApiError } from "./errors";

const PAGE = { items: [], total: 0, page: 1, page_size: 25 };

async function signedIn(token = "token-1") {
  server.use(http.post(`${API}/auth/login`, () => HttpResponse.json(tokens(token))));
  await signIn(account.email, "an-invented-test-password");
}

describe("refresh", () => {
  it("ten requests with an expired token cause one refresh", async () => {
    await signedIn("old-token");
    let refreshes = 0;
    server.use(
      http.post(`${API}/auth/refresh`, async () => {
        refreshes += 1;
        await delay(20);
        return HttpResponse.json(tokens("new-token"));
      }),
      http.get(`${API}/patients`, ({ request }) =>
        request.headers.get("Authorization") === "Bearer new-token"
          ? HttpResponse.json(PAGE)
          : HttpResponse.json(errorBody("AUTH_TOKEN_EXPIRED"), { status: 401 }),
      ),
    );
    const results = await Promise.all(Array.from({ length: 10 }, (_, i) => searchByName(`Child ${i}`)));
    expect(results).toHaveLength(10);
    expect(refreshes).toBe(1);
    expect(getAccessToken()).toBe("new-token");
  });

  it("StrictMode start-up causes one refresh", async () => {
    const counter = { refresh: 0 };
    applyDefaults(counter);
    renderApp("/app", { strict: true });
    expect(await screen.findByRole("heading", { name: "Home" })).toBeInTheDocument();
    expect(counter.refresh).toBe(1);
  });

  it("calling start twice shares one refresh", async () => {
    const counter = { refresh: 0 };
    applyDefaults(counter);
    await Promise.all([startSession(), startSession(), refreshSession().catch(() => undefined)]);
    expect(counter.refresh).toBe(1);
  });

  it("a refresh that fails with 503 does not sign out", async () => {
    await signedIn("old-token");
    server.use(
      http.post(`${API}/auth/refresh`, () => HttpResponse.json(errorBody("AUTH_UNAVAILABLE"), { status: 503 })),
      http.get(`${API}/patients`, () => HttpResponse.json(errorBody("AUTH_TOKEN_EXPIRED"), { status: 401 })),
    );
    await expect(searchByName("Ada")).rejects.toMatchObject({ kind: "server", status: 503 });
    expect(getSession().status).toBe("signed_in");
  });

  it("start-up without the server offers to try again instead of signing out", async () => {
    server.use(http.post(`${API}/auth/refresh`, () => HttpResponse.error()));
    await startSession();
    expect(getSession().status).toBe("unreachable");
  });

  it("a refresh refused with 401 ends the session but keeps the account for the dialog", async () => {
    await signedIn("old-token");
    server.use(
      http.post(`${API}/auth/refresh`, () => HttpResponse.json(errorBody("AUTH_TOKEN_INVALID"), { status: 401 })),
      http.get(`${API}/patients`, () => HttpResponse.json(errorBody("AUTH_TOKEN_EXPIRED"), { status: 401 })),
    );
    await expect(searchByName("Ada")).rejects.toBeInstanceOf(ApiError);
    expect(getSession().status).toBe("ended");
    expect(getAccessToken()).toBeNull();
  });
});

describe("saving", () => {
  it("a POST is sent once after a network failure, and reported as unconfirmed", async () => {
    await signedIn();
    let posts = 0;
    server.use(
      http.post(`${API}/otp/admissions/:id/visits`, () => {
        posts += 1;
        return HttpResponse.error();
      }),
    );
    const failure = await recordVisit("33333333-3333-4333-8333-333333333333", { visit_date: "2026-12-30" }).catch((error: unknown) => error);
    expect(failure).toMatchObject({ kind: "offline", unconfirmed: true });
    expect(posts).toBe(1);
  });

  it("after AUTH_TOKEN_EXPIRED the POST is repeated exactly once", async () => {
    await signedIn("old-token");
    let posts = 0;
    server.use(
      http.post(`${API}/auth/refresh`, () => HttpResponse.json(tokens("new-token"))),
      http.post(`${API}/otp/admissions/:id/visits`, ({ request }) => {
        posts += 1;
        return request.headers.get("Authorization") === "Bearer new-token"
          ? HttpResponse.json({ id: "v1" }, { status: 201 })
          : HttpResponse.json(errorBody("AUTH_TOKEN_EXPIRED"), { status: 401 });
      }),
    );
    await recordVisit("33333333-3333-4333-8333-333333333333", { visit_date: "2026-12-30" });
    expect(posts).toBe(2);
  });
});

describe("sign-out", () => {
  it("clears the query cache and the token", async () => {
    applyDefaults();
    server.use(http.post(`${API}/auth/logout`, () => new HttpResponse(null, { status: 204 })));
    const { queryClient } = renderApp("/app");
    expect(await screen.findByRole("heading", { name: "Home" })).toBeInTheDocument();
    await waitFor(() => expect(queryClient.getQueryCache().getAll().length).toBeGreaterThan(0));
    await signOut();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(getAccessToken()).toBeNull();
    expect(await screen.findByRole("heading", { name: "Sign in to CMAM-DHRS" })).toBeInTheDocument();
  });
});

describe("the session ends during work", () => {
  it("opens the sign-in dialog over the form, keeps what was typed, and saves once after signing in", async () => {
    applyDefaults();
    const facility = { id: "44444444-4444-4444-8444-444444444444", type: "facility", name: "Invented Health Post", code: null, parent_id: null, is_active: true, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z" };
    server.use(http.get(`${API}/locations`, () => HttpResponse.json({ items: [facility], total: 1, page: 1, page_size: 100 })));
    const user = userEvent.setup();
    renderApp("/app/patients/new");
    const site = await screen.findByLabelText("Site of registration");
    await within(site).findByRole("option", { name: facility.name });
    await user.selectOptions(site, facility.id);
    await user.type(screen.getByLabelText("First name"), "Amina");
    await user.type(screen.getByLabelText("Last name (surname)"), "Testchild");

    let posts = 0;
    server.use(
      http.post(`${API}/patients`, () => {
        posts += 1;
        if (posts === 1) return HttpResponse.json(errorBody("AUTH_SESSION_REVOKED"), { status: 401 });
        return HttpResponse.json(
          { id: "55555555-5555-4555-8555-555555555555", first_name: "Amina", middle_name: null, last_name: "Testchild", sex: null, date_of_birth: null, registration_location: facility, created_at: "2026-12-30T10:00:00Z", registered_by_user_id: account.id, updated_at: "2026-12-30T10:00:00Z", caregivers: [] },
          { status: 201 },
        );
      }),
      http.post(`${API}/auth/login`, () => HttpResponse.json(tokens("token-2"))),
    );
    await user.click(screen.getByRole("button", { name: "Register the child" }));

    expect(await screen.findByRole("heading", { name: "Sign in again" })).toBeInTheDocument();
    expect(getSession().status).toBe("ended");
    expect((screen.getByLabelText("First name") as HTMLInputElement).value).toBe("Amina");

    await user.type(screen.getByLabelText("Email"), account.email);
    await user.type(screen.getByLabelText("Password"), "an-invented-test-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Sign in again" })).not.toBeInTheDocument());
    expect(getSession().status).toBe("signed_in");
    expect((screen.getByLabelText("First name") as HTMLInputElement).value).toBe("Amina");

    await user.click(screen.getByRole("button", { name: "Register the child" }));
    expect(await screen.findByRole("heading", { name: "The child is registered" })).toBeInTheDocument();
    expect(posts).toBe(2);
  });
});
