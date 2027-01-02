// Checks left open by Stage 19: no sideways scroll at 360, 768 and 1366 px; filtered against
// unfiltered lists; and three session journeys on the real backend (two tabs across a token
// expiry, a session revoked while a visit form is filled, a connection cut after sending).
// Invented children only. The stack gives access tokens a one-minute life (see e2e/stack.ts).
import { expect, test, type Page } from "@playwright/test";
import { API_ORIGIN, WEB_ORIGIN } from "./stack";
import { SITE_NAMES, admin, apiSession, chooseWorkingSite, daysAgo, seedOtpChild, signIn, siteId, type ApiSession } from "./helpers";

async function noSidewaysScroll(page: Page, where: string) {
  await expect(page.getByRole("main").getByText("Loading…")).toHaveCount(0);
  const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(widths.scroll, `sideways scroll on ${where} (${widths.scroll} > ${widths.client})`).toBeLessThanOrEqual(widths.client);
}

test("no page scrolls sideways", async ({ page, request }, info) => {
  const api = await apiSession(request);
  const child = await seedOtpChild(api, { first_name: "Zainab", last_name: `Wide${info.project.name}` }, { admittedDaysAgo: 30, visitsDaysAgo: [23] });
  await signIn(page);
  await chooseWorkingSite(page, SITE_NAMES.facility);
  const pages: [string, string][] = [
    ["home", "/app"],
    ["children", "/app/patients"],
    ["register", "/app/patients/new"],
    ["child", `/app/patients/${child.patientId}`],
    ["admission", `/app/patients/${child.patientId}/admissions/new`],
    ["otp record", `/app/otp/${child.admissionId}`],
    ["checks", `/app/otp/${child.admissionId}/checks`],
    ["new visit", `/app/otp/${child.admissionId}/visits/new`],
    ["assessment", `/app/otp/${child.admissionId}/assessment`],
    ["medicines", `/app/otp/${child.admissionId}/treatments`],
    ["home visits", `/app/otp/${child.admissionId}/home-visits`],
    ["new transfer", `/app/otp/${child.admissionId}/transfers/new`],
    ["exit", `/app/otp/${child.admissionId}/exit`],
    ["follow-up", "/app/follow-up"],
    ["transfers", "/app/transfers"],
    ["defaulters", "/app/defaulters"],
    ["sites", "/app/sites"],
    ["profile", "/app/profile"],
  ];
  for (const [name, path] of pages) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await noSidewaysScroll(page, `${info.project.name} ${name}`);
  }
});

/** The number in "N in total" under a list. */
async function shownTotal(page: Page): Promise<number> {
  const main = page.getByRole("main");
  await expect(main.getByText("Loading…")).toHaveCount(0);
  const text = await main.getByText(/^\d+ in total$/).first().textContent();
  return Number((text ?? "").split(" ")[0]);
}

async function apiTotal(api: ApiSession, path: string): Promise<number> {
  return (await api.get<{ total: number }>(path)).total;
}

test("each filtered list shows what the server returns for the same filter", async ({ page, request }, info) => {
  test.skip(info.project.name !== "desktop", "One run is enough: the filters are the same at every size.");
  const api = await apiSession(request);
  const other = await siteId(api, SITE_NAMES.otherFacility);
  // One child at the other site, with a long absence, so that each filter changes the list.
  await seedOtpChild(api, { first_name: "Hauwa", last_name: "Filtered" }, { admittedDaysAgo: 40, visitsDaysAgo: [33], site: SITE_NAMES.otherFacility });

  await signIn(page);

  // Follow-up list: all sites, then one site, then a minimum of missed visits.
  await page.goto("/app/follow-up");
  const allFollowUp = await shownTotal(page);
  expect(allFollowUp).toBe(await apiTotal(api, "/otp/follow-up-list?page_size=1"));
  await page.getByLabel("Site", { exact: true }).selectOption({ label: SITE_NAMES.otherFacility });
  await page.getByRole("button", { name: "Show" }).click();
  const siteFollowUp = await shownTotal(page);
  expect(siteFollowUp).toBe(await apiTotal(api, `/otp/follow-up-list?page_size=1&service_location_id=${other}`));
  expect(siteFollowUp).toBeGreaterThan(0);
  expect(siteFollowUp).toBeLessThan(allFollowUp);
  await page.getByLabel(/^At least this many missed visits/).fill("2");
  await page.getByRole("button", { name: "Show" }).click();
  const absentFollowUp = await shownTotal(page);
  expect(absentFollowUp).toBe(
    await apiTotal(api, `/otp/follow-up-list?page_size=1&service_location_id=${other}&min_recorded_consecutive_absences=2`),
  );
  expect(absentFollowUp).toBeLessThanOrEqual(siteFollowUp);

  // Defaulters: all, then one site, then "Death reported: No".
  await page.goto("/app/defaulters");
  const allDefaulters = await shownTotal(page);
  expect(allDefaulters).toBe(await apiTotal(api, "/otp/defaulters?page_size=1"));
  await page.getByLabel("Site", { exact: true }).selectOption({ label: SITE_NAMES.facility });
  await page.getByRole("button", { name: "Show" }).click();
  const facility = await siteId(api, SITE_NAMES.facility);
  const siteDefaulters = await shownTotal(page);
  expect(siteDefaulters).toBe(await apiTotal(api, `/otp/defaulters?page_size=1&service_location_id=${facility}`));
  expect(siteDefaulters).toBeLessThanOrEqual(allDefaulters);
  await page.getByLabel("Death reported").selectOption({ label: "No" });
  await page.getByRole("button", { name: "Show" }).click();
  expect(await shownTotal(page)).toBe(
    await apiTotal(api, `/otp/defaulters?page_size=1&service_location_id=${facility}&death_reported=false`),
  );

  // Transfers, with no working site: each status tab against the server.
  await page.goto("/app/transfers");
  const tabs = page.getByRole("tablist", { name: "Transfer status" }).getByRole("tab");
  await expect(tabs.first()).toBeVisible();
  const count = await tabs.count();
  expect(count).toBeGreaterThan(1);
  const seen: number[] = [];
  for (let index = 0; index < count; index += 1) {
    await tabs.nth(index).click();
    seen.push(await shownTotal(page));
  }
  const all = await apiTotal(api, "/transfers?page_size=1");
  expect(Math.max(...seen)).toBeLessThanOrEqual(all);
});

test("two tabs keep working across an access-token expiry", async ({ browser }, info) => {
  test.skip(info.project.name !== "desktop", "Session behaviour is the same at every size.");
  test.setTimeout(240_000);
  const context = await browser.newContext({ baseURL: WEB_ORIGIN, locale: "en-GB", timezoneId: "Africa/Lagos" });
  const first = await context.newPage();
  await signIn(first);
  const second = await context.newPage();
  await second.goto("/app/follow-up");
  await expect(second.getByRole("heading", { level: 1, name: "Follow-up" })).toBeVisible();

  // The access tokens of both tabs expire (one-minute life on this stack).
  await first.waitForTimeout(70_000);

  // Both tabs load data at the same moment: one refresh runs at a time, and neither is signed out.
  await Promise.all([first.goto("/app/defaulters"), second.reload()]);
  for (const page of [first, second]) {
    await expect(page.getByRole("main").getByText(/^\d+ in total$/).first()).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sign in again" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Sign in to CMAM-DHRS" })).toHaveCount(0);
  }
  // And once more, in the other order, after a second expiry would not have been needed.
  await Promise.all([second.goto("/app/transfers"), first.goto("/app/follow-up")]);
  await expect(first.getByRole("main").getByText(/^\d+ in total$/).first()).toBeVisible();
  await expect(second.getByRole("heading", { name: "Transfers" })).toBeVisible();
  await expect(first.getByRole("heading", { name: "Sign in again" })).toHaveCount(0);
  await expect(second.getByRole("heading", { name: "Sign in again" })).toHaveCount(0);
  await context.close();
});

async function visitCount(api: ApiSession, admissionId: string): Promise<number> {
  const body = await api.get<unknown>(`/otp/admissions/${admissionId}/visits`);
  return Array.isArray(body) ? body.length : (body as { items: unknown[] }).items.length;
}

async function fillVisit(page: Page, date: string) {
  await expect(page.getByRole("heading", { name: "New visit" })).toBeVisible();
  await page.getByLabel(/^Date of visit/).fill(date);
  await page.getByLabel(/^Weight \(kg\)/).fill("6.6");
  await page.getByRole("textbox", { name: /^MUAC/ }).fill("112");
  await page.getByLabel(/^Appetite test/).selectOption({ label: "Good" });
  await page.getByLabel(/^Name of examiner/).fill("Nurse Session");
  await expect(page.getByText("Looking up the table…")).toHaveCount(0);
}

test("a session revoked while a visit form is filled: the form is kept and one visit is saved", async ({ page, request }, info) => {
  test.skip(info.project.name !== "desktop", "Session behaviour is the same at every size.");
  const api = await apiSession(request);
  const child = await seedOtpChild(api, { first_name: "Safiya", last_name: "Revoked" }, { admittedDaysAgo: 14 });
  await signIn(page);
  await page.goto(`/app/otp/${child.admissionId}/visits/new`);
  await fillVisit(page, daysAgo(7));

  // Signed out everywhere from another device.
  const { email, password } = admin();
  const login = await request.post(`${API_ORIGIN}/api/v1/auth/login`, {
    headers: { Origin: WEB_ORIGIN, "X-CSRF-Guard": "1" },
    data: { email, password },
  });
  const token = ((await login.json()) as { access_token: string }).access_token;
  const out = await request.post(`${API_ORIGIN}/api/v1/auth/logout-all`, {
    headers: { Origin: WEB_ORIGIN, "X-CSRF-Guard": "1", Authorization: `Bearer ${token}` },
  });
  expect(out.ok()).toBe(true);

  await page.getByRole("button", { name: "Save the visit" }).click();
  const dialog = page.getByRole("dialog", { name: "Sign in again" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Email").fill(email);
  await dialog.getByLabel("Password", { exact: true }).fill(password);
  await dialog.getByRole("button", { name: "Sign in" }).click();
  await expect(dialog).toHaveCount(0);

  // What was typed is still there; nothing was saved by the refused request.
  await expect(page.getByLabel(/^Weight \(kg\)/)).toHaveValue("6.6");
  await expect(page.getByLabel(/^Name of examiner/)).toHaveValue("Nurse Session");
  const fresh = await apiSession(request);
  expect(await visitCount(fresh, child.admissionId)).toBe(0);

  await page.getByRole("button", { name: "Save the visit" }).click();
  await expect(page.getByText("The visit is saved")).toBeVisible();
  expect(await visitCount(fresh, child.admissionId)).toBe(1);
});

test("a connection cut after the visit was sent: 'could not confirm', and no second record", async ({ page, request }, info) => {
  test.skip(info.project.name !== "desktop", "Session behaviour is the same at every size.");
  const api = await apiSession(request);
  const child = await seedOtpChild(api, { first_name: "Rahama", last_name: "Cut" }, { admittedDaysAgo: 14 });
  await signIn(page);
  await page.goto(`/app/otp/${child.admissionId}/visits/new`);
  await fillVisit(page, daysAgo(6));

  // The request reaches the server and is saved there; the answer never reaches the browser.
  let sent = 0;
  await page.route(`**/api/v1/otp/admissions/${child.admissionId}/visits`, async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    sent += 1;
    await route.fetch();
    await route.abort("connectionreset");
  });
  await page.getByRole("button", { name: "Save the visit" }).click();
  await expect(page.getByText(/We could not confirm that this was saved/)).toBeVisible();
  expect(sent).toBe(1);
  expect(await visitCount(api, child.admissionId)).toBe(1);
  // No second request is sent by itself.
  await page.waitForTimeout(3_000);
  expect(sent).toBe(1);
  expect(await visitCount(api, child.admissionId)).toBe(1);
  await page.unroute(`**/api/v1/otp/admissions/${child.admissionId}/visits`);
});
