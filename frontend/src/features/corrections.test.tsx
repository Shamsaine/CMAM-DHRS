// Corrections and the HIV section, through the real pages. Invented children only.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { access as baseAccess, applyDefaults, renderApp } from "../test/app";
import { errorBody } from "../test/fixtures";
import { API, server } from "../test/server";
import { ConflictReview, type Conflict } from "./shared/correction";

const ID = "99999999-9999-4999-8999-999999999999";
const VERSION_1 = "2026-12-30T08:00:00.123456Z";
const VERSION_2 = "2026-12-30T08:05:00.654321Z";

const admission = {
  id: ID,
  patient: { id: "p1", first_name: "Hadiza", middle_name: null, last_name: "Inventedname" },
  component_enrollment: { status: "active", service_location: { id: "s1", name: "Invented Clinic" } },
};

function assessment(overrides: Record<string, unknown> = {}) {
  return {
    id: "a1",
    otp_admission_id: ID,
    hiv_status_visible: false,
    reported_problems: "Poor appetite",
    diarrhoea: null,
    updated_at: VERSION_1,
    ...overrides,
  };
}

function withPermissions(...permissions: string[]) {
  server.use(http.get(`${API}/access/me`, () => HttpResponse.json({ ...baseAccess, permissions: [...baseAccess.permissions, ...permissions] })));
}

describe("conflict review", () => {
  const conflict: Conflict<{ updated_at: string }, Record<string, unknown>> = {
    latest: { updated_at: VERSION_2 },
    saved: { weight_kg: "7.4", reported_problems: "Cough" },
    mine: { weight_kg: "7.2", reported_problems: "Fever" },
    keys: ["weight_kg", "reported_problems"],
  };

  it("chooses nothing for the user and saves only after every field is chosen", async () => {
    const user = userEvent.setup();
    const onResolve = vi.fn();
    render(
      <ConflictReview conflict={conflict} label={(key) => String(key)} describe={(_key, value) => String(value)} onResolve={onResolve} onCancel={() => undefined} />,
    );
    const dialog = await screen.findByRole("dialog");
    for (const radio of within(dialog).getAllByRole("radio")) expect(radio).not.toBeChecked();
    const save = within(dialog).getByRole("button", { name: "Save my choices" });
    expect(save).toBeDisabled();

    const weight = within(dialog).getByRole("group", { name: "weight_kg" });
    await user.click(within(weight).getByRole("radio", { name: /Your value/ }));
    expect(save).toBeDisabled();
    const problems = within(dialog).getByRole("group", { name: "reported_problems" });
    expect(within(problems).getByText("Cough")).toBeInTheDocument();
    await user.click(within(problems).getByRole("radio", { name: /Saved now/ }));
    expect(save).toBeEnabled();
    await user.click(save);
    expect(onResolve).toHaveBeenCalledWith(["weight_kg"]);
  });
});

describe("assessment: HIV section and correction", () => {
  function serve(record: Record<string, unknown>) {
    applyDefaults();
    server.use(
      http.get(`${API}/otp/admissions/${ID}`, () => HttpResponse.json(admission)),
      http.get(`${API}/otp/admissions/${ID}/assessment`, () => HttpResponse.json(record)),
    );
  }

  it("shows no HIV section, in view or correction, when hiv_status_visible is false", async () => {
    serve(assessment());
    withPermissions("otp.assessments.read", "otp.assessments.correct");
    const user = userEvent.setup();
    renderApp(`/app/otp/${ID}/assessment`);
    expect(await screen.findByText("Poor appetite")).toBeInTheDocument();
    expect(screen.queryByText("HIV status (restricted)")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Correct this record" }));
    expect(await screen.findByLabelText(/Problems reported by the caregiver/)).toBeInTheDocument();
    expect(screen.queryByText("HIV status (restricted)")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("On ART")).not.toBeInTheDocument();
  });

  it("keeps the HIV section closed when it may be seen", async () => {
    serve(assessment({ hiv_status_visible: true, hiv_test_date: null, hiv_test_result: null, on_art: true, on_cotrimoxazole_prophylaxis: null }));
    withPermissions("otp.assessments.read", "otp.hiv_status.read");
    renderApp(`/app/otp/${ID}/assessment`);
    const summary = await screen.findByText("HIV status (restricted)");
    expect(summary.closest("details")).not.toHaveAttribute("open");
  });

  it("sends only the changed field with the exact version, and on a conflict asks field by field", async () => {
    serve(assessment());
    withPermissions("otp.assessments.read", "otp.assessments.correct");
    const bodies: Record<string, unknown>[] = [];
    let patches = 0;
    server.use(
      http.patch(`${API}/otp/admissions/${ID}/assessment`, async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        patches += 1;
        if (patches === 1) return HttpResponse.json(errorBody("OTP_ASSESSMENT_VERSION_CONFLICT", "Changed by someone else."), { status: 409 });
        return HttpResponse.json(assessment({ reported_problems: "Fever", updated_at: "2026-12-30T08:10:00.000001Z" }));
      }),
    );
    const user = userEvent.setup();
    renderApp(`/app/otp/${ID}/assessment`);
    await user.click(await screen.findByRole("button", { name: "Correct this record" }));
    const field = await screen.findByLabelText(/Problems reported by the caregiver/);
    await user.clear(field);
    await user.type(field, "Fever");
    // Someone else saves first.
    server.use(http.get(`${API}/otp/admissions/${ID}/assessment`, () => HttpResponse.json(assessment({ reported_problems: "Cough", updated_at: VERSION_2 }))));
    await user.click(screen.getByRole("button", { name: "Save correction" }));

    expect(bodies[0]).toEqual({ reported_problems: "Fever", expected_updated_at: VERSION_1 });
    const dialog = await screen.findByRole("dialog", { name: "Someone else saved this record first" });
    expect(within(dialog).getByText("Cough")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Save my choices" })).toBeDisabled();
    await user.click(within(dialog).getByRole("radio", { name: /Your value/ }));
    await user.click(within(dialog).getByRole("button", { name: "Save my choices" }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(bodies[1]).toEqual({ reported_problems: "Fever", expected_updated_at: VERSION_2 });
  });

  it("saves nothing when nothing changed", async () => {
    serve(assessment());
    withPermissions("otp.assessments.read", "otp.assessments.correct");
    const patch = vi.fn();
    server.use(http.patch(`${API}/otp/admissions/${ID}/assessment`, () => { patch(); return HttpResponse.json({}); }));
    const user = userEvent.setup();
    renderApp(`/app/otp/${ID}/assessment`);
    await user.click(await screen.findByRole("button", { name: "Correct this record" }));
    await user.click(await screen.findByRole("button", { name: "Save correction" }));
    expect(await screen.findByText("Nothing was changed, so nothing was saved.")).toBeInTheDocument();
    expect(patch).not.toHaveBeenCalled();
  });
});
