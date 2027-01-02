// Stage 20: the monthly report (RPT-01), the children behind a number (RPT-02), the print view
// (RPT-03) and the overview (DSH-01) on the real backend. A small history is entered through the
// API; every number on screen is compared with what the API returns for the same month and place.
// Invented children only. Other tests add children to the same database, so the numbers are
// read from the API, never written into this file.
import { expect, test, type Page } from "@playwright/test";
import { SITE_NAMES, apiSession, chooseWorkingSite, daysAgo, expectAccessible, seedOtpChild, shot, signIn, siteId, type ApiSession } from "./helpers";

type Totals = Record<"a" | "b1" | "b2" | "c" | "d" | "e1" | "e2" | "e3" | "e4" | "f" | "g" | "h", number>;
type Monthly = { totals: Totals; month_complete: boolean };

const LINE_NAMES: Record<keyof Totals, string> = {
  a: "Total beginning of the month (A)",
  b1: "New cases 6–59 months (B1)",
  b2: "New cases, other (B2)",
  c: "Old cases (C)",
  d: "Total admissions (D)",
  e1: "Discharged: recovered (E1)",
  e2: "Discharged: death (E2)",
  e3: "Discharged: defaulter (E3)",
  e4: "Discharged: non-recovered (E4)",
  f: "Transfers (F)",
  g: "Total exits (G)",
  h: "Total end of the month (H)",
};

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

async function monthly(api: ApiSession, month: string, place: string): Promise<Monthly> {
  return api.get<Monthly>(`/reports/otp/monthly?month=${month}&location_id=${place}`);
}

async function loaded(page: Page) {
  await expect(page.getByRole("main").getByText("Loading…")).toHaveCount(0);
}

/** Each line on screen shows the API's number: a link when it is not 0, plain text when it is. */
async function expectTotals(page: Page, totals: Totals) {
  await loaded(page);
  const main = page.getByRole("main");
  for (const [key, name] of Object.entries(LINE_NAMES) as [keyof Totals, string][]) {
    const links = main.getByRole("link", { name: new RegExp(`^${escape(name)}: \\d+\\. Open the list of children$`) });
    if (totals[key] === 0) await expect(links, name).toHaveCount(0);
    else await expect(main.getByRole("link", { name: `${name}: ${totals[key]}. Open the list of children` }), name).toBeVisible();
  }
}

async function noSidewaysScroll(page: Page, where: string) {
  await loaded(page);
  const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(widths.scroll, `sideways scroll on ${where} (${widths.scroll} > ${widths.client})`).toBeLessThanOrEqual(widths.client);
}

test("the monthly report, its lists, the print view and the overview show the server's numbers", async ({ page, request }, info) => {
  const api = await apiSession(request);
  const site = await siteId(api, SITE_NAMES.facility);
  const lga = await siteId(api, SITE_NAMES.lga);
  const last = `Report${info.project.name}`;

  // A small history: one child recovered, one still in care, one old case with a transfer.
  const exitDate = daysAgo(62);
  const month = exitDate.slice(0, 7);
  const recovered = await seedOtpChild(api, { first_name: "Maryam", last_name: last }, { admittedDaysAgo: 75, visitsDaysAgo: [68] });
  const recoveredExit = await api.post<{ id: string; updated_at: string }>(`/otp/admissions/${recovered.admissionId}/exit`, {
    exit_category_code: "recovered",
    exit_date: exitDate,
  });
  await seedOtpChild(api, { first_name: "Hauwa", last_name: last }, { admittedDaysAgo: 70 });
  const before = await monthly(api, month, site);
  expect(before.totals.e1).toBeGreaterThanOrEqual(1);

  await signIn(page);
  await chooseWorkingSite(page, SITE_NAMES.facility);

  // RPT-01: the report of the month of the exit, for the site.
  await page.goto(`/app/reports?month=${month}&place=${site}`);
  await expect(page.getByRole("heading", { level: 1, name: "Monthly CMAM report" })).toBeVisible();
  await expectTotals(page, before.totals);
  expect(await page.title()).not.toContain(last);
  expect(page.url()).not.toContain(last);
  await noSidewaysScroll(page, `${info.project.name} report`);
  await shot(page, info, "rpt01-report");

  // RPT-02: the children behind E1, then back.
  await page.getByRole("link", { name: `${LINE_NAMES.e1}: ${before.totals.e1}. Open the list of children` }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Children behind a number" })).toBeVisible();
  await loaded(page);
  await expect(page.getByRole("main").getByText(`${before.totals.e1} in total`)).toBeVisible();
  if (before.totals.e1 <= 25) await expect(page.getByRole("link", { name: `Maryam ${last}` })).toBeVisible();
  expect(page.url()).toContain("line=e1");
  expect(page.url()).not.toContain(last);
  expect(await page.title()).not.toContain(last);
  await noSidewaysScroll(page, `${info.project.name} children`);
  await shot(page, info, "rpt02-children");
  await page.getByRole("link", { name: "Back to the report" }).click();
  await expectTotals(page, before.totals);

  // Another place and another month: the numbers follow the API.
  await page.getByLabel("Place", { exact: true }).selectOption(lga);
  await expect(page).toHaveURL(new RegExp(`place=${lga}`));
  await expectTotals(page, (await monthly(api, month, lga)).totals);
  const later = daysAgo(2).slice(0, 7);
  await page.getByLabel("Month", { exact: true }).fill(later);
  await expect(page).toHaveURL(new RegExp(`month=${later}`));
  await expectTotals(page, (await monthly(api, later, lga)).totals);

  // RPT-03: the print view has no child's name and no HIV totals by default.
  await page.goto(`/app/reports/print?month=${month}&place=${site}`);
  await expect(page.getByRole("heading", { name: "MONTHLY CMAM SUMMARY" })).toBeVisible();
  await expect(page.getByText("HIV totals not included")).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText(last);
  await noSidewaysScroll(page, `${info.project.name} print view`);
  await shot(page, info, "rpt03-print");
  if (info.project.name === "desktop") {
    await page.emulateMedia({ media: "print" });
    await expect(page.getByRole("button", { name: "Print" })).toBeHidden();
    await expect(page.getByRole("navigation", { name: "Monthly CMAM report" })).toBeHidden();
    await page.screenshot({ path: `e2e/screenshots/${info.project.name}/rpt03-print-media.png`, fullPage: true });
    const pdf = await page.pdf({ format: "A4", landscape: true, printBackground: true });
    expect(pdf.byteLength).toBeGreaterThan(1000);
    await page.emulateMedia({ media: "screen" });
  }

  // DSH-01: the overview's figures are the API's numbers.
  await page.goto(`/app/reports/overview?month=${month}&place=${site}`);
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  await loaded(page);
  const figures = page.getByRole("region", { name: "This month" });
  await expect(figures.getByText(String(before.totals.h), { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText("HIV");
  await noSidewaysScroll(page, `${info.project.name} overview`);
  await shot(page, info, "dsh01-overview");

  // A corrected exit date moves the child from one month to the other; both reports change.
  if (info.project.name === "desktop") {
    const newDate = daysAgo(5);
    const newMonth = newDate.slice(0, 7);
    const beforeNew = await monthly(api, newMonth, site);
    await api.patch(`/otp/exits/${recoveredExit.id}`, { expected_updated_at: recoveredExit.updated_at, exit_date: newDate });
    const afterOld = await monthly(api, month, site);
    const afterNew = await monthly(api, newMonth, site);
    expect(afterOld.totals.e1).toBe(before.totals.e1 - 1);
    expect(afterNew.totals.e1).toBe(beforeNew.totals.e1 + 1);
    await page.goto(`/app/reports?month=${month}&place=${site}`);
    await expectTotals(page, afterOld.totals);
    await page.goto(`/app/reports?month=${newMonth}&place=${site}`);
    await expectTotals(page, afterNew.totals);
  }
});

test("every report page passes the accessibility check with a list open", async ({ page, request }, info) => {
  test.skip(info.project.name !== "desktop", "The report test above checks each page at every size.");
  const api = await apiSession(request);
  const site = await siteId(api, SITE_NAMES.facility);
  await signIn(page);
  const month = daysAgo(2).slice(0, 7);
  await page.goto(`/app/reports?month=${month}&place=${site}`);
  await loaded(page);
  await page.locator("details").filter({ hasText: "HIV totals" }).locator("summary").click();
  await expectAccessible(page, "report with HIV totals open");
  await page.goto(`/app/reports/overview?month=${month}&place=all`);
  await loaded(page);
  for (const summary of await page.getByText("Show as table").all()) await summary.click();
  await expectAccessible(page, "overview with every table open");
  await page.goto(`/app/reports/children?month=${month}&place=${site}&line=d`);
  await loaded(page);
  await expectAccessible(page, "children behind D");
});
