// The monthly report, the list behind a number, the print view and the overview (Stage 20),
// through the real pages. Every number comes from the mocked server; the pages only show it.
// Invented places and children only.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { access as baseAccess, applyDefaults, renderApp } from "../../test/app";
import { errorBody } from "../../test/fixtures";
import { API, server } from "../../test/server";

const SITE = { id: "11111111-1111-4111-8111-111111111111", name: "Invented Clinic", type: "facility", code: null };
const LGA = { id: "22222222-2222-4222-8222-222222222222", name: "Invented LGA", type: "lga", code: null };
const STATE = { id: "33333333-3333-4333-8333-333333333333", name: "Invented State", type: "state", code: null };

const target = (value: string, operator: ">" | "<" = ">") => ({ rule_key: "reporting.target.x", operator, value, unit: "%", status: "provisional" });
const rate = (count: number, denominator: number, percentage: string, goal: ReturnType<typeof target>, result: "met" | "not_met") => ({
  count,
  denominator,
  percentage,
  target: goal,
  result,
});

function totals(overrides: Record<string, unknown> = {}) {
  return {
    a: 4,
    b1: 3,
    b2: 1,
    c: 2,
    not_classified: 0,
    d: 6,
    e1: 2,
    e2: 1,
    e3: 0,
    e4: 0,
    discharges: 3,
    f: 1,
    f_inpatient: 1,
    f_outpatient: 0,
    g: 4,
    h: 6,
    unexplained_exits: 0,
    rates: {
      recovered: rate(2, 3, "66.7", target("75"), "not_met"),
      died: rate(1, 3, "33.3", target("10", "<"), "not_met"),
      defaulter: rate(0, 3, "0.0", target("15", "<"), "met"),
      non_recovered: { count: 0, denominator: 3, percentage: "0.0", target: null, result: null },
    },
    ...overrides,
  };
}

function report(overrides: Record<string, unknown> = {}, totalsOverrides: Record<string, unknown> = {}) {
  const all = totals(totalsOverrides);
  return {
    place: { place: SITE, lga: LGA, state: STATE },
    month: "2026-11",
    first_day: "2026-11-01",
    last_day: "2026-11-30",
    counted_to: "2026-11-30",
    month_complete: true,
    calculated_at: "2026-12-05T09:00:00Z",
    totals: all,
    new_cases_by_sex: { male: 2, female: 1, not_recorded: 1, total: 4 },
    relapses: 1,
    rutf: { sachets_given: 287, boxes_given: "1.9", sachets_per_box: 150, visits_without_sachets: 2 },
    changes: { confirmed_alive: 1, death_reported: 0 },
    row_level: "site",
    rows: [{ place: SITE, totals: all }],
    sites_with_records: 1,
    not_included: ["inpatient_outcomes", "rutf_stock", "rutf_at_admission", "sites_functional", "reports_received"],
    sending_date: { level: "facility_to_lga", day: 5, date: "2026-12-05" },
    rule_set: { code: "NG-CMAM-2010", status: "provisional" },
    ...overrides,
  };
}

const HIV = { tested: 7, positive: 2, negative: 5, no_test_date: 1 };

function month(code: string, h: number, rates: unknown, complete = true) {
  return {
    month: code,
    first_day: `${code}-01`,
    last_day: `${code}-28`,
    month_complete: complete,
    a: 0,
    new_cases: 3,
    old_cases: 1,
    not_classified: 0,
    d: 4,
    e1: 2,
    e2: 1,
    e3: 0,
    e4: 0,
    discharges: 3,
    f: 0,
    g: 3,
    h,
    rates,
  };
}

function trend() {
  const rates = totals().rates;
  return {
    place: { place: SITE, lga: LGA, state: STATE },
    month: "2026-11",
    months: [month("2026-09", 5, null), month("2026-10", 8, rates), month("2026-11", 6, rates, false)],
    new_cases: {
      total: 4,
      by_sex: { male: 2, female: 1, not_recorded: 1, total: 4 },
      by_age_group: { under_6: 0, from_6_to_23: 2, from_24_to_59: 1, from_60: 0, not_recorded: 1 },
      criteria: { oedema: 1, muac: 3, wfh: 0, none: 0 },
      referral: { community: 2, self_referral: 1, from_other_centre: 0, from_inpatient: 0, not_recorded: 1 },
      relapses: 1,
    },
    targets: { recovered: target("75"), died: target("10", "<"), defaulter: target("15", "<") },
    calculated_at: "2026-12-05T09:00:00Z",
    rule_set: { code: "NG-CMAM-2010", status: "provisional" },
  };
}

const READ_ALL = ["reports.read", "otp.admissions.read", "otp.exits.read", "transfers.read"];

function serve({ monthly = report(), permissions = READ_ALL }: { monthly?: Record<string, unknown>; permissions?: string[] } = {}) {
  applyDefaults();
  const calls: URL[] = [];
  server.use(
    http.get(`${API}/access/me`, () =>
      HttpResponse.json({ ...baseAccess, permissions: [...baseAccess.permissions.filter((p) => !READ_ALL.includes(p)), ...permissions] }),
    ),
    http.get(`${API}/reports/otp/monthly`, ({ request }) => {
      calls.push(new URL(request.url));
      return HttpResponse.json(monthly);
    }),
    http.get(`${API}/reports/otp/trend`, () => HttpResponse.json(trend())),
  );
  return calls;
}

const PATH = "/app/reports?month=2026-11&place=all";

describe("RPT-01 monthly report", () => {
  it("shows the server's numbers, rates in words, and links each number to its list", async () => {
    const calls = serve();
    renderApp(PATH);
    const table = await screen.findByRole("table", { name: "Monthly CMAM summary (Annex 9)" });
    expect(within(table).getByRole("link", { name: "Total end of the month (H): 6. Open the list of children" })).toHaveAttribute(
      "href",
      "/app/reports/children?month=2026-11&place=all&line=h",
    );
    // A 0 is a plain number, not a link.
    expect(within(table).queryByRole("link", { name: /Discharged: defaulter \(E3\)/ })).toBeNull();
    expect(screen.getAllByText("66.7 % (2 of 3)").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Does not meet the target").length).toBeGreaterThan(0);
    expect(screen.getByText("1.9 boxes of 150 sachets")).toBeInTheDocument();
    expect(screen.getAllByText("Not in the system yet").length).toBe(3);
    expect(calls[0]?.searchParams.get("month")).toBe("2026-11");
    expect(calls[0]?.searchParams.has("location_id")).toBe(false);
    // No HIV section without the HIV view.
    expect(screen.queryByText("HIV totals")).toBeNull();
  });

  it("says when a month is not finished", async () => {
    serve({ monthly: report({ month_complete: false, counted_to: "2026-11-20" }) });
    renderApp(PATH);
    expect(await screen.findByRole("note")).toHaveTextContent("This month is not finished: numbers so far. Counted up to");
  });

  it("shows 'No discharges' instead of a rate", async () => {
    serve({ monthly: report({}, { e1: 0, e2: 0, discharges: 0, rates: null }) });
    renderApp(PATH);
    expect(await screen.findByText("No child was discharged in this month, so there is no rate.")).toBeInTheDocument();
    expect(screen.queryByText(/ % \(/)).toBeNull();
  });

  it("warns about admissions that are not classified", async () => {
    serve({ monthly: report({}, { not_classified: 2 }) });
    renderApp(PATH);
    expect(await screen.findByText("2 admissions are not classified")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Complete these records" })).toHaveAttribute("href", "/app/reports/children?month=2026-11&place=all&line=nc");
  });

  it("raises an alert when care ended with no exit and no transfer", async () => {
    serve({ monthly: report({}, { unexplained_exits: 1 }) });
    renderApp(PATH);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("This report does not add up")).toBeInTheDocument();
    expect(within(alert).getByText(/1 child's OTP care ended with no exit and no transfer/)).toBeInTheDocument();
  });

  it("says there are no records for the place", async () => {
    serve({ monthly: report({ sites_with_records: 0, rows: [] }, { a: 0, b1: 0, b2: 0, c: 0, d: 0, e1: 0, e2: 0, discharges: 0, f: 0, f_inpatient: 0, g: 0, h: 0, rates: null }) });
    renderApp(PATH);
    expect(await screen.findByText("There are no OTP records for this place in this month.")).toBeInTheDocument();
  });

  it("shows no number when loading fails, and tries again", async () => {
    applyDefaults();
    let attempts = 0;
    server.use(
      http.get(`${API}/access/me`, () => HttpResponse.json({ ...baseAccess, permissions: [...baseAccess.permissions, ...READ_ALL] })),
      http.get(`${API}/reports/otp/monthly`, () => {
        attempts += 1;
        return attempts === 1 ? HttpResponse.json(errorBody("INTERNAL_ERROR", "x"), { status: 500 }) : HttpResponse.json(report());
      }),
    );
    const user = userEvent.setup();
    renderApp(PATH);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("The report could not be loaded. No numbers are shown.")).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Monthly CMAM summary (Annex 9)" })).toBeNull();
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table", { name: "Monthly CMAM summary (Annex 9)" })).toBeInTheDocument();
  });

  it("keeps HIV totals closed until opened, for staff who may see them", async () => {
    serve({ monthly: { ...report(), hiv: HIV } });
    const user = userEvent.setup();
    renderApp(PATH);
    const summary = await screen.findByText("HIV totals");
    const details = summary.closest("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    await user.click(summary);
    expect(details.open).toBe(true);
    expect(within(details).getByText("7")).toBeInTheDocument();
  });

  it("shows numbers but no list links without the list permission", async () => {
    serve({ permissions: ["reports.read"] });
    renderApp(PATH);
    const table = await screen.findByRole("table", { name: "Monthly CMAM summary (Annex 9)" });
    expect(within(table).queryAllByRole("link")).toEqual([]);
  });

  it("keeps only ids and the month in the address", async () => {
    serve();
    const { router } = renderApp(PATH);
    await screen.findByRole("table", { name: "Monthly CMAM summary (Annex 9)" });
    expect(router.state.location.search).toBe("?month=2026-11&place=all");
  });
});

describe("RPT-02 children behind a number", () => {
  it("lists the children the server counts, with a link to each record", async () => {
    serve();
    server.use(
      http.get(`${API}/reports/otp/monthly/children`, ({ request }) => {
        expect(new URL(request.url).searchParams.get("line")).toBe("e2");
        return HttpResponse.json({
          items: [
            {
              admission_id: "44444444-4444-4444-8444-444444444444",
              first_name: "Amina",
              middle_name: null,
              last_name: "Inventedname",
              registration_number: "OTP-0001",
              site: SITE,
              date: "2026-11-12",
            },
          ],
          total: 1,
          page: 1,
          page_size: 25,
          line: "e2",
          month: "2026-11",
        });
      }),
    );
    renderApp("/app/reports/children?month=2026-11&place=all&line=e2");
    expect(await screen.findByText(/Amina/)).toBeInTheDocument();
    expect(screen.getByText(/Registration number: OTP-0001/)).toBeInTheDocument();
    // The page title never carries a child's name.
    await waitFor(() => expect(document.title).not.toMatch(/Amina|Inventedname/));
  });
});

describe("RPT-03 print view", () => {
  it("has no child's name and leaves HIV totals out unless ticked", async () => {
    serve({ monthly: { ...report(), hiv: HIV } });
    const user = userEvent.setup();
    renderApp("/app/reports/print?month=2026-11&place=all");
    expect(await screen.findByText("MONTHLY CMAM SUMMARY")).toBeInTheDocument();
    expect(screen.getByText("HIV totals not included")).toBeInTheDocument();
    expect(screen.queryByText(/Tested in this month 7/)).toBeNull();
    const sheet = document.querySelector(".print-sheet") as HTMLElement;
    expect(sheet.textContent).not.toMatch(/Amina|Inventedname/);
    expect(within(sheet).queryAllByRole("link")).toEqual([]);
    expect(within(sheet).queryAllByRole("button")).toEqual([]);
    await user.click(screen.getByRole("checkbox", { name: "Include HIV totals" }));
    expect(screen.getByText(/Tested in this month 7/)).toBeInTheDocument();
  });

  it("marks a month that is not finished as not final", async () => {
    serve({ monthly: report({ month_complete: false }) });
    renderApp("/app/reports/print?month=2026-11&place=all");
    expect(await screen.findByText("Not final")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Include HIV totals" })).toBeNull();
  });
});

describe("DSH-01 overview", () => {
  it("shows the server's figures and charts whose tables carry the same numbers", async () => {
    serve({ monthly: { ...report(), hiv: HIV } });
    renderApp("/app/reports/overview?month=2026-11&place=all");
    const chart = await screen.findByRole("region", { name: "Children in OTP at the end of each month" });
    const rows = within(chart).getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent))).toEqual([["5"], ["8"], ["6"]]);
    const rates = screen.getByRole("region", { name: "Recovered, death and defaulter rates each month" });
    const first = within(rates).getAllByRole("row")[1] as HTMLElement;
    // A month without discharges has no rate: a gap, never 0.
    expect(within(first).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["No discharges", "No discharges", "No discharges"]);
    // HIV totals never reach the overview.
    expect(document.body.textContent).not.toMatch(/HIV/);
  });
});
