import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type TransferListItem = components["schemas"]["TransferListItem"];

export function childrenInOtp(siteId: string | null) {
  return unwrap(
    api.GET("/api/v1/otp/follow-up-list", {
      params: { query: { filters: { service_location_id: siteId }, page_size: 5 } },
    }),
  );
}

export function openHomeVisits(siteId: string | null) {
  return unwrap(
    api.GET("/api/v1/otp/home-visits", {
      params: { query: { filters: { status: "requested", service_location_id: siteId }, page_size: 5 } },
    }),
  );
}

/**
 * GET /transfers cannot be filtered by site. Load every page of the unresolved (pending)
 * transfers, then filter by origin or destination in the browser.
 */
export async function allPendingTransfers(): Promise<TransferListItem[]> {
  const items: TransferListItem[] = [];
  for (let page = 1; ; page += 1) {
    const result = await unwrap(
      api.GET("/api/v1/transfers", { params: { query: { filters: { status: "pending" }, page, page_size: 100 } } }),
    );
    items.push(...result.items);
    if (items.length >= result.total || result.items.length === 0) return items;
  }
}
