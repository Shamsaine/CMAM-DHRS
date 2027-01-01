import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server, API } from "../test/server";
import { flattenQuery } from "./query";
import { searchByName, searchByRegistrationNumber } from "../features/patients/api";
import { listAllVisits } from "../features/otp/api";
import { allPendingTransfers, childrenInOtp, openHomeVisits } from "../features/home/api";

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

describe("filters are sent flat, in one place", () => {
  it("flattens one level and drops blanks", () => {
    expect(flattenQuery({ filters: { q: "Ada", sex_code: null, date_of_birth: "" }, page: 1 })).toBe("q=Ada&page=1");
    expect(flattenQuery({ filters: { status: "pending" }, page_size: 100 })).toBe("status=pending&page_size=100");
  });

  it("never sends filters[...]", () => {
    expect(flattenQuery({ filters: { a: 1 } })).not.toContain("filters");
  });
});

describe("the real URL of every filtered list the app uses", () => {
  it("patients by name", async () => {
    const urls = capture("/patients");
    await searchByName("Ada Test");
    expect(urls[0]?.search).toBe("?q=Ada+Test&page=1&page_size=25");
  });

  it("OTP admissions by exact registration number", async () => {
    const urls = capture("/otp/admissions");
    await searchByRegistrationNumber("OTP/001");
    expect(urls[0]?.searchParams.get("otp_registration_number")).toBe("OTP/001");
    expect([...urls[0]!.searchParams.keys()].some((key) => key.startsWith("filters"))).toBe(false);
  });

  it("visits of an admission, every page", async () => {
    const urls = capture(`/otp/admissions/${ADMISSION}/visits`, { items: [], total: 0, page: 1, page_size: 100, admission: {} });
    await listAllVisits(ADMISSION);
    expect(urls[0]?.search).toBe("?page=1&page_size=100");
  });

  it("follow-up list for the working site", async () => {
    const urls = capture("/otp/follow-up-list");
    await childrenInOtp(SITE);
    expect(urls[0]?.searchParams.get("service_location_id")).toBe(SITE);
  });

  it("follow-up list for all sites sends no site", async () => {
    const urls = capture("/otp/follow-up-list");
    await childrenInOtp(null);
    expect(urls[0]?.searchParams.has("service_location_id")).toBe(false);
  });

  it("open home visits", async () => {
    const urls = capture("/otp/home-visits");
    await openHomeVisits(SITE);
    expect(urls[0]?.searchParams.get("status")).toBe("requested");
    expect(urls[0]?.searchParams.get("service_location_id")).toBe(SITE);
  });

  it("pending transfers, all pages", async () => {
    const urls: URL[] = [];
    server.use(
      http.get(`${API}/transfers`, ({ request }) => {
        const url = new URL(request.url);
        urls.push(url);
        const page = Number(url.searchParams.get("page"));
        const item = { id: `t${page}` };
        return HttpResponse.json({ items: [item], total: 2, page, page_size: 100 });
      }),
    );
    const items = await allPendingTransfers();
    expect(items).toHaveLength(2);
    expect(urls.map((url) => url.search)).toEqual(["?status=pending&page=1&page_size=100", "?status=pending&page=2&page_size=100"]);
  });
});
