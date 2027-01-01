import { describe, expect, it } from "vitest";
import { formatDate, formatTimestamp, isAfterUtcToday, isIsoDate, utcToday } from "./dates";

describe("dates around midnight in Lagos (UTC+1)", () => {
  // 00:30 in Lagos on 1 January 2027 is 23:30 UTC on 31 December 2026.
  const halfPastMidnightLagos = new Date("2026-12-31T23:30:00Z");

  it("uses the UTC date as today, like the server", () => {
    expect(utcToday(halfPastMidnightLagos)).toBe("2026-12-31");
  });

  it("treats the Lagos date as future until 01:00 Lagos time", () => {
    expect(isAfterUtcToday("2027-01-01", halfPastMidnightLagos)).toBe(true);
    expect(isAfterUtcToday("2026-12-31", halfPastMidnightLagos)).toBe(false);
    expect(isAfterUtcToday("2027-01-01", new Date("2027-01-01T00:00:00Z"))).toBe(false);
  });

  it("shows timestamps in Lagos time", () => {
    expect(formatTimestamp("2026-12-31T23:30:00.123456Z")).toBe("1 Jan 2027, 00:30");
  });

  it("shows a calendar date without moving it by a time zone", () => {
    expect(formatDate("2027-01-01")).toBe("1 Jan 2027");
    expect(formatDate(null)).toBe("");
  });

  it("checks real calendar dates", () => {
    expect(isIsoDate("2027-02-29")).toBe(false);
    expect(isIsoDate("2028-02-29")).toBe(true);
    expect(isIsoDate("2027-1-1")).toBe(false);
  });
});
