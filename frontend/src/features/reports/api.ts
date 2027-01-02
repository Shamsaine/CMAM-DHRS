// The monthly report (RPT-01/02/03) and the overview (DSH-01) read three endpoints. The server
// counts everything: this file only fetches. No number is added, divided or compared here.
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isMonthCode, lastCompleteMonth } from "../../lib/dates";
import { useWorkingSite } from "../shared/workingSite";

export type MonthlyReport = components["schemas"]["MonthlyReport"];
export type MonthlyReportWithHiv = components["schemas"]["MonthlyReportWithHiv"];
export type AnyMonthlyReport = MonthlyReport | MonthlyReportWithHiv;
export type Totals = components["schemas"]["Totals"];
export type Rate = components["schemas"]["Rate"];
export type Rates = components["schemas"]["Rates"];
export type Target = components["schemas"]["Target"];
export type ReportRow = components["schemas"]["Row"];
export type Trend = components["schemas"]["Trend"];
export type TrendMonth = components["schemas"]["TrendMonth"];
export type ChildPage = components["schemas"]["ChildPage"];
export type PlaceView = components["schemas"]["PlaceView"];

/** Lines that open a list of children (P77). There is no list for HIV. */
export const LINES = ["a", "b1", "b2", "c", "nc", "d", "e1", "e2", "e3", "e4", "f", "g", "h", "ux", "k1", "k2"] as const;
export type Line = (typeof LINES)[number];

export function isLine(value: string | null): value is Line {
  return value !== null && (LINES as readonly string[]).includes(value);
}

export function hasHiv(report: AnyMonthlyReport): report is MonthlyReportWithHiv {
  return "hiv" in report;
}

/** The place and month chosen, in the address bar (ids and month only), so a report opens again. */
export function useReportChoice() {
  const [params, setParams] = useSearchParams();
  const { siteId } = useWorkingSite();
  const monthParam = params.get("month");
  const month = isMonthCode(monthParam) ? monthParam : lastCompleteMonth();
  // "all" is all places in scope; without a place the report starts with the "Working at" site.
  const placeParam = params.get("place");
  const place = placeParam === "all" ? null : (placeParam ?? siteId);
  function choose(next: { month?: string; place?: string | null }) {
    const merged = new URLSearchParams(params);
    if (next.month !== undefined) merged.set("month", next.month);
    if (next.place !== undefined) merged.set("place", next.place ?? "all");
    setParams(merged);
  }
  function query(extra: Record<string, string> = {}): string {
    const out = new URLSearchParams({ month, place: place ?? "all", ...extra });
    return out.toString();
  }
  return { month, place, choose, query };
}

export function getMonthly(month: string, place: string | null) {
  return unwrap(
    api.GET("/api/v1/reports/otp/monthly", { params: { query: { month, location_id: place } } }),
  ) as Promise<AnyMonthlyReport>;
}

export function useMonthly(month: string, place: string | null) {
  // Never keep numbers of another place or month on screen while the next ones load.
  return useQuery({ queryKey: ["reports", "monthly", month, place], queryFn: () => getMonthly(month, place) });
}

export function useTrend(month: string, place: string | null, months = 12) {
  return useQuery({
    queryKey: ["reports", "trend", month, place, months],
    queryFn: () => unwrap(api.GET("/api/v1/reports/otp/trend", { params: { query: { month, months, location_id: place } } })),
  });
}

export function useChildren(month: string, place: string | null, line: Line, page: number) {
  return useQuery({
    queryKey: ["reports", "children", month, place, line, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/reports/otp/monthly/children", {
          params: { query: { month, line, location_id: place, page, page_size: 25 } },
        }),
      ),
  });
}

/** Every place the user may choose (demo scale: the first page of 100). */
export function usePlaces() {
  return useQuery({
    queryKey: ["locations", "all-types"],
    queryFn: () => unwrap(api.GET("/api/v1/locations", { params: { query: { page_size: 100 } } })),
  });
}
