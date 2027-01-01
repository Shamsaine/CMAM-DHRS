// The real URLs of the Part B lists: filters flat, blanks left out.
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { API, server } from "../test/server";
import { toDefaulterFilters } from "../features/defaulters/DefaultersPage";
import { listDefaulters } from "../features/exits/api";
import { listFollowUp, toFollowUpFilters } from "../features/follow-up/FollowUpPage";
import { listAdmissionHomeVisits } from "../features/home-visits/api";
import { listAllTreatments } from "../features/treatments/api";
import { listAllTransfers } from "../features/transfers/api";

const SITE = "11111111-1111-4111-8111-111111111111";
const ADMISSION = "22222222-2222-4222-8222-222222222222";

function capture(path: string, body: Record<string, unknown> = { items: [], total: 0, page: 1, page_size: 25 }) {
  const urls: URL[] = [];
  server.use(
    http.get(`${API}${path}`, ({ request }) => {
      urls.push(new URL(request.url));
      return HttpResponse.json(body);
    }),
  );
  return urls;
}

const noFiltersKey = (url: URL | undefined) => [...(url?.searchParams.keys() ?? [])].some((key) => key.startsWith("filters"));

describe("Part B list URLs", () => {
  it("follow-up list with every filter", async () => {
    const urls = capture("/otp/follow-up-list");
    await listFollowUp(toFollowUpFilters({ site: SITE, minAbsences: "2", lastAttendedBefore: "2026-12-01", openHomeVisit: "no" }), 2);
    expect(urls[0]?.search).toBe(`?service_location_id=${SITE}&min_recorded_consecutive_absences=2&last_attended_before=2026-12-01&has_open_home_visit=false&page=2&page_size=25`);
  });

  it("follow-up list with blank filters sends only paging", async () => {
    const urls = capture("/otp/follow-up-list");
    await listFollowUp(toFollowUpFilters({ site: "", minAbsences: "", lastAttendedBefore: "", openHomeVisit: "" }), 1);
    expect(urls[0]?.search).toBe("?page=1&page_size=25");
  });

  it("defaulters", async () => {
    const urls = capture("/otp/defaulters");
    await listDefaulters(toDefaulterFilters({ site: "", exitFrom: "2026-11-01", exitTo: "2026-12-31", confirmation: "unconfirmed", deathReported: "no" }), 1);
    expect(urls[0]?.search).toBe("?exit_date_from=2026-11-01&exit_date_to=2026-12-31&confirmation=unconfirmed&death_reported=false&page=1&page_size=25");
    expect(noFiltersKey(urls[0])).toBe(false);
  });

  it("transfers by status, every page", async () => {
    const urls = capture("/transfers", { items: [], total: 0, page: 1, page_size: 100 });
    await listAllTransfers({ status: "pending" });
    expect(urls[0]?.search).toBe("?status=pending&page=1&page_size=100");
  });

  it("home visits of an admission", async () => {
    const urls = capture(`/otp/admissions/${ADMISSION}/home-visits`, { items: [], total: 0, page: 1, page_size: 100 });
    await listAdmissionHomeVisits(ADMISSION);
    expect(urls[0]?.search).toBe("?page=1&page_size=100");
  });

  it("medicines of an admission", async () => {
    const urls = capture(`/otp/admissions/${ADMISSION}/treatments`, { items: [], total: 0, page: 1, page_size: 100, hiv_status_visible: false });
    await listAllTreatments(ADMISSION);
    expect(urls[0]?.searchParams.get("page")).toBe("1");
    expect(noFiltersKey(urls[0])).toBe(false);
  });
});
