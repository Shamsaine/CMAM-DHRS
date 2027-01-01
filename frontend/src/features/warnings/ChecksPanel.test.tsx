import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { createQueryClient } from "../../app/queryClient";
import { errorBody } from "../../test/fixtures";
import { API, server } from "../../test/server";
import { ChecksPanel } from "./ChecksPanel";

const ID = "66666666-6666-4666-8666-666666666666";

function base(overrides: Record<string, unknown> = {}) {
  return {
    otp_admission_id: ID,
    enrollment_status: "active",
    evaluated_on: "2026-12-30",
    rule_set_code: "ng_fmoh_2010_provisional",
    rule_set_status: "provisional",
    note: "These checks compare what was recorded with the national guideline. Staff decide. A check never records anything.",
    facts: null,
    warnings: [],
    cannot_be_checked: [],
    checked_without_warning: [],
    not_covered: [],
    ...overrides,
  };
}

function show(body: unknown, status = 200, id = ID) {
  server.use(http.get(`${API}/otp/admissions/${id}/warnings`, () => HttpResponse.json(body as object, { status })));
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <ChecksPanel admissionId={id} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("checks against the national guideline", () => {
  it("groups warnings by action with the brief's headings and shows the server's message unchanged", async () => {
    const message = "Weight at the last 3 visits went down: 6.4 kg on 2 Dec, 6.3 kg on 9 Dec, 6.2 kg on 16 Dec (Table 4.14, p.46).";
    show(
      base({
        warnings: [
          { code: "WEIGHT_LOSS_REFER", action: "refer_sc", message, values: { weights: ["6.4", "6.3", "6.2"] }, rule_keys: ["otp.refer_sc.weight_loss_visits"], source_reference: "2010 Table 4.14 p.46 [37]", flags: {} },
          { code: "VITAMIN_A_WITH_OEDEMA", action: "information", message: "Do NOT give vitamin A to a child with oedema at admission (as printed).", values: {}, rule_keys: [], source_reference: "2010 p.40", flags: {} },
        ],
        cannot_be_checked: [{ code: "TEMPERATURE", reason: "missing_data" }],
        not_covered: [{ criterion: "Chest in-drawing", source: "Table 4.14", note: null }],
      }),
    );
    expect(await screen.findByRole("heading", { name: "Guideline lists for referral to stabilisation care" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "For information" })).toBeInTheDocument();
    expect(screen.getByText(message)).toBeInTheDocument();
    expect(screen.getByText("Source: 2010 Table 4.14 p.46 [37]")).toBeInTheDocument();
    expect(screen.getByText("Checks that could not be made (1)")).toBeInTheDocument();
    expect(screen.getByText("Signs the checks do not cover (1)")).toBeInTheDocument();
    // The link opens an empty form: no reason in the URL.
    expect(screen.getByRole("link", { name: "Open the transfer form" })).toHaveAttribute("href", `/app/otp/${ID}/transfers/new`);
  });

  it("without warnings says what could not be checked, never that all is well", async () => {
    show(base({ cannot_be_checked: [{ code: "APPETITE_TEST", reason: "missing_data" }, { code: "REFUSED_SC", reason: "not_visible" }] }));
    expect(await screen.findByText("No warning from the checks that could be made. 2 checks could not be made.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/✓|all clear|no problems/i);
  });

  it("a failed load says so, with a retry, and never looks like no warning", async () => {
    show(errorBody("INTERNAL_SERVER_ERROR"), 500);
    expect(await screen.findByText("The checks could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText(/No warning/)).not.toBeInTheDocument();
  });

  it("for ended care shows the server's note only", async () => {
    show(base({ enrollment_status: "ended", note: "OTP care has ended; the checks are not run." }));
    expect(await screen.findByText("OTP care has ended; the checks are not run.")).toBeInTheDocument();
    expect(screen.queryByText(/No warning/)).not.toBeInTheDocument();
    expect(screen.queryByText(/could not be made/)).not.toBeInTheDocument();
  });

  it("an unknown code still shows its message", async () => {
    show(base({ warnings: [{ code: "NEW_CHECK_2027", action: "investigate", message: "A check added on the server later.", values: {}, rule_keys: [], source_reference: "Somewhere", flags: {} }] }));
    expect(await screen.findByText("Check NEW_CHECK_2027")).toBeInTheDocument();
    expect(screen.getByText("A check added on the server later.")).toBeInTheDocument();
  });

  it("discharge criteria are a list of statuses, never a score", async () => {
    show(
      base({
        warnings: [
          {
            code: "DISCHARGE_CRITERIA",
            action: "discharge_check",
            message: "Discharge criteria of Table 4.16 (p.48) as recorded.",
            values: { criteria: [
              { admission_criterion: "muac", criterion: "MUAC at the last 2 attended visits", status: "not_met", dates: ["2026-12-23"] },
              { admission_criterion: "muac", criterion: "Sustained weight gain", status: "staff_judge", dates: [] },
            ] },
            rule_keys: [],
            source_reference: "2010 Table 4.16 p.48",
            flags: {},
          },
        ],
      }),
    );
    expect(await screen.findByText("Not met")).toBeInTheDocument();
    expect(screen.getByText("For staff to judge")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/%|ready for discharge/i);
  });

  it("shows the full note on the first view of a record, its short form after that", async () => {
    const fresh = "67676767-6767-4767-8767-676767676767";
    show(base({ otp_admission_id: fresh }), 200, fresh);
    expect(await screen.findByText(/A check never records anything\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show less" }));
    expect(screen.queryByText(/A check never records anything\./)).not.toBeInTheDocument();
  });
});
