// Seeds the invented site tree and one registered child through the real API.
import { test } from "@playwright/test";
import { SITE_NAMES, apiSession } from "./helpers";

interface Created {
  id: string;
}

test("seed the invented sites and a child to compare against", async ({ request }) => {
  const api = await apiSession(request);
  const state = await api.post<Created>("/locations", { type: "state", name: SITE_NAMES.state });
  const lga = await api.post<Created>("/locations", { type: "lga", name: SITE_NAMES.lga, parent_id: state.id });
  const ward = await api.post<Created>("/locations", { type: "ward", name: SITE_NAMES.ward, parent_id: lga.id });
  const facility = await api.post<Created>("/locations", {
    type: "facility",
    name: SITE_NAMES.facility,
    parent_id: ward.id,
  });
  await api.post<Created>("/locations", { type: "facility", name: SITE_NAMES.otherFacility, parent_id: ward.id });

  // An invented child already registered: registering the same details again shows the review.
  await api.post("/patients", {
    first_name: "Amina",
    last_name: "Bello",
    sex_code: "female",
    date_of_birth: "2025-03-14",
    registration_location_id: facility.id,
    duplicate_review_confirmed: false,
  });
});
