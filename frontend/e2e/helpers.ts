import { mkdirSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { resolve } from "node:path";
import { expect, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import { API_ORIGIN, WEB_ORIGIN } from "./stack";

// Invented data only. The test administrator is created by the global set-up.
export const SITE_NAMES = {
  state: "Test State",
  lga: "Test LGA",
  ward: "Test Ward",
  facility: "Demo Health Post",
  otherFacility: "Demo Clinic North",
};

export function admin() {
  const email = process.env.E2E_ADMIN_EMAIL;
  const password = process.env.E2E_ADMIN_PASSWORD;
  if (!email || !password) throw new Error("The global set-up did not create the test administrator.");
  return { email, password };
}

/** Signs in through the page, as a person would. */
export async function signIn(page: Page) {
  const { email, password } = admin();
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/app$/);
}

/** An API session for seeding, as the browser would send it (same Origin and CSRF guard). */
export async function apiSession(request: APIRequestContext) {
  const { email, password } = admin();
  const login = await request.post(`${API_ORIGIN}/api/v1/auth/login`, {
    headers: { Origin: WEB_ORIGIN, "X-CSRF-Guard": "1" },
    data: { email, password },
  });
  expect(login.status(), "seed sign-in").toBe(200);
  let token = ((await login.json()) as { access_token: string }).access_token;
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  // Access tokens live one minute on this stack: sign in again when one has expired.
  async function renew() {
    const again = await request.post(`${API_ORIGIN}/api/v1/auth/login`, {
      headers: { Origin: WEB_ORIGIN, "X-CSRF-Guard": "1" },
      data: { email, password },
    });
    expect(again.status(), "seed sign-in").toBe(200);
    token = ((await again.json()) as { access_token: string }).access_token;
    headers.Authorization = `Bearer ${token}`;
  }
  async function send(method: "get" | "post" | "patch", path: string, data?: unknown) {
    const call = () => request[method](`${API_ORIGIN}/api/v1${path}`, { headers, data });
    let response = await call();
    if (response.status() === 401) {
      await renew();
      response = await call();
    }
    return response;
  }
  return {
    async post<T>(path: string, data: unknown): Promise<T> {
      const response = await send("post", path, data);
      if (!response.ok()) throw new Error(`POST ${path} answered ${response.status()}: ${await response.text()}`);
      return (await response.json()) as T;
    },
    async get<T>(path: string): Promise<T> {
      const response = await send("get", path);
      if (!response.ok()) throw new Error(`GET ${path} answered ${response.status()}`);
      return (await response.json()) as T;
    },
    async patch<T>(path: string, data: unknown): Promise<T> {
      const response = await send("patch", path, data);
      if (!response.ok()) throw new Error(`PATCH ${path} answered ${response.status()}: ${await response.text()}`);
      return (await response.json()) as T;
    },
  };
}

export type ApiSession = Awaited<ReturnType<typeof apiSession>>;

/** The id of an invented site from the seed. */
export async function siteId(api: ApiSession, name: string): Promise<string> {
  const page = await api.get<{ items: { id: string; name: string }[] }>("/locations?page_size=100");
  const site = page.items.find((item) => item.name === name);
  if (!site) throw new Error(`No seeded site named ${name}`);
  return site.id;
}

/** An invented child admitted to OTP some days ago, with visits on the given days ago. */
export async function seedOtpChild(
  api: ApiSession,
  child: { first_name: string; last_name: string; sex_code?: string; date_of_birth?: string },
  options: { admittedDaysAgo?: number; visitsDaysAgo?: number[]; site?: string } = {},
) {
  const site = await siteId(api, options.site ?? SITE_NAMES.facility);
  const patient = await api.post<{ id: string }>("/patients", {
    sex_code: "female",
    date_of_birth: "2025-04-01",
    ...child,
    registration_location_id: site,
    duplicate_review_confirmed: true,
    duplicate_review_note: "Invented child for browser tests.",
  });
  const admission = await api.post<{ id: string; updated_at: string }>("/otp/admissions", {
    patient_id: patient.id,
    service_location_id: site,
    admission_date: daysAgo(options.admittedDaysAgo ?? 21),
    age_months: 13,
    weight_kg: "6.4",
    height_length_cm: "71.5",
    muac_mm: 108,
    admission_criterion_muac: true,
  });
  const visits: { id: string; updated_at: string }[] = [];
  for (const [index, days] of (options.visitsDaysAgo ?? []).entries()) {
    visits.push(
      await api.post("/otp/admissions/" + admission.id + "/visits", {
        visit_date: daysAgo(days),
        visit_number: index + 2,
        weight_kg: (6.5 + index * 0.2).toFixed(1),
        muac_mm: 110 + index * 2,
        rutf_test_code: "good",
        rutf_sachets_dispensed: 14,
      }),
    );
  }
  return { site, patientId: patient.id, admissionId: admission.id, visits };
}

/** Fails on any WCAG 2.0/2.1 A or AA, or WCAG 2.2 AA, violation axe finds on the page as it is now. */
export async function expectAccessible(page: Page, where: string) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  const found = results.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  expect(found, `accessibility on ${where}`).toEqual([]);
}

/** Saves a full-page screenshot under e2e/screenshots/<project>/ (ignored by Git), then checks accessibility. */
export async function shot(page: Page, info: TestInfo, name: string) {
  const folder = resolve(import.meta.dirname, "screenshots", info.project.name);
  mkdirSync(folder, { recursive: true });
  await page.screenshot({ path: resolve(folder, `${name}.png`), fullPage: true, animations: "disabled" });
  await expectAccessible(page, `${info.project.name} ${name}`);
}

export async function chooseWorkingSite(page: Page, name: string) {
  const select = page.getByLabel("Working at");
  await expect(select.getByRole("option", { name })).toBeAttached();
  await select.selectOption({ label: name });
}

/** A date some days before today, in UTC, as the API reads dates. */
export function daysAgo(days: number): string {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() - days);
  return date.toISOString().slice(0, 10);
}
