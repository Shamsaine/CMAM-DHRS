import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp, applyDefaults } from "../../test/app";
import { errorBody } from "../../test/fixtures";
import { API, server } from "../../test/server";
import { toPatientCreate, emptyRegister } from "./RegisterPage";

const facility = { id: "77777777-7777-4777-8777-777777777777", type: "facility", name: "Invented Clinic", code: null, parent_id: null, is_active: true, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z" };
const existing = {
  id: "88888888-8888-4888-8888-888888888888",
  first_name: "Zainab",
  middle_name: null,
  last_name: "Inventedname",
  sex: { id: "s", code: "female", label: "Female" },
  date_of_birth: "2025-06-01",
  registration_location: facility,
  created_at: "2026-11-01T00:00:00Z",
};

describe("form to request", () => {
  it("leaves blanks out as null and sends no caregiver without names", () => {
    const body = toPatientCreate({ ...emptyRegister(facility.id), first_name: " Zainab ", last_name: "Inventedname" });
    expect(body).toEqual({
      registration_location_id: facility.id,
      first_name: "Zainab",
      middle_name: null,
      last_name: "Inventedname",
      sex_code: null,
      date_of_birth: null,
      primary_caregiver: null,
      duplicate_review_confirmed: false,
    });
  });

  it("confirms a duplicate review only when asked", () => {
    const body = toPatientCreate({ ...emptyRegister(facility.id), first_name: "A", last_name: "B" }, { note: "" });
    expect(body.duplicate_review_confirmed).toBe(true);
    expect(body.duplicate_review_note).toBeNull();
  });
});

describe("PAT-03 duplicate review", () => {
  async function fillAndSave() {
    applyDefaults();
    server.use(http.get(`${API}/locations`, () => HttpResponse.json({ items: [facility], total: 1, page: 1, page_size: 100 })));
    const user = userEvent.setup();
    renderApp("/app/patients/new");
    const site = await screen.findByLabelText("Site of registration");
    await within(site).findByRole("option", { name: facility.name });
    await user.selectOptions(site, facility.id);
    await user.type(screen.getByLabelText("First name"), "Zainab");
    await user.type(screen.getByLabelText("Last name (surname)"), "Inventedname");
    return user;
  }

  it("shows the candidates beside the new child with reasons in words, and never confirms by itself", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post(`${API}/patients`, async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(
          errorBody("PATIENT_DUPLICATE_REVIEW_REQUIRED", "Review.", { candidates: [{ patient: existing, match_level: "strong", reasons: ["same_first_name", "same_last_name"] }], has_more: false }),
          { status: 409 },
        );
      }),
    );
    const user = await fillAndSave();
    await user.click(screen.getByRole("button", { name: "Register the child" }));
    expect(await screen.findByRole("heading", { name: "Is this a child who is already registered?" })).toBeInTheDocument();
    expect(screen.getByText("New child (not saved)")).toBeInTheDocument();
    expect(screen.getByText("Strong match")).toBeInTheDocument();
    expect(screen.getByText("Same first name")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "This is the same child" })).toHaveAttribute("href", `/app/patients/${existing.id}`);
    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({ duplicate_review_confirmed: false });
  });

  it("a different child needs a deliberate confirmation before it is sent", async () => {
    const bodies: Record<string, unknown>[] = [];
    server.use(
      http.post(`${API}/patients`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        bodies.push(body);
        if (!body.duplicate_review_confirmed) {
          return HttpResponse.json(errorBody("PATIENT_DUPLICATE_REVIEW_REQUIRED", "Review.", { candidates: [{ patient: existing, match_level: "possible", reasons: ["same_last_name"] }], has_more: true }), { status: 409 });
        }
        return HttpResponse.json({ ...existing, id: "99999999-9999-4999-8999-999999999999", updated_at: "2026-12-30T00:00:00Z", registered_by_user_id: "u", caregivers: [] }, { status: 201 });
      }),
    );
    const user = await fillAndSave();
    await user.click(screen.getByRole("button", { name: "Register the child" }));
    await user.click(await screen.findByRole("button", { name: "This is a different child" }));
    const confirm = screen.getByRole("button", { name: "Register as a different child" });
    expect(confirm).toBeDisabled();
    expect(screen.getByText("There are more similar children than shown here.")).toBeInTheDocument();
    await user.click(screen.getByLabelText("I have compared the details and this is a different child."));
    await user.click(confirm);
    expect(await screen.findByRole("heading", { name: "The child is registered" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Admit to OTP" })).toBeInTheDocument();
    expect(bodies.map((body) => body.duplicate_review_confirmed)).toEqual([false, true]);
  });
});
