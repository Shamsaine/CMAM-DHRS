import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { StrictMode } from "react";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import { onClear } from "../api/session";
import { createQueryClient } from "../app/queryClient";
import { routes } from "../app/router";
import { WorkingSiteProvider } from "../features/shared/workingSite";
import { account, tokens } from "./fixtures";
import { API, server } from "./server";

const empty = { items: [], total: 0, page: 1, page_size: 25 };

export const access = {
  user_id: account.id,
  global_roles: [{ code: "system_administrator", name: "System administrator" }],
  permissions: ["patients.read", "patients.create", "locations.read", "locations.manage", "otp.admissions.read", "otp.admissions.create", "otp.visits.read", "otp.visits.create", "transfers.read", "otp.exits.read"],
  location_scopes: [],
};

/** Answers for the reads every page makes, so a test only states what it is about. */
export function defaultHandlers(counter?: { refresh: number }) {
  return [
    http.post(`${API}/auth/refresh`, () => {
      if (counter) counter.refresh += 1;
      return HttpResponse.json(tokens("token-1"));
    }),
    http.get(`${API}/access/me`, () => HttpResponse.json(access)),
    http.get(`${API}/locations`, () => HttpResponse.json(empty)),
    http.get(`${API}/reference-data/sets/:code/values`, () => HttpResponse.json({ ...empty, page_size: 100 })),
    http.get(`${API}/otp/follow-up-list`, () => HttpResponse.json(empty)),
    http.get(`${API}/otp/home-visits`, () => HttpResponse.json(empty)),
    http.get(`${API}/transfers`, () => HttpResponse.json({ ...empty, page_size: 100 })),
  ];
}

export function renderApp(path: string, { strict = false } = {}) {
  const queryClient = createQueryClient();
  const stop = onClear(() => queryClient.clear());
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const tree = (
    <QueryClientProvider client={queryClient}>
      <WorkingSiteProvider>
        <RouterProvider router={router} />
      </WorkingSiteProvider>
    </QueryClientProvider>
  );
  const view = render(strict ? <StrictMode>{tree}</StrictMode> : tree);
  return { ...view, queryClient, router, stop };
}

export function applyDefaults(counter?: { refresh: number }) {
  server.use(...defaultHandlers(counter));
}
