import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type Location = components["schemas"]["cmam_dhrs__modules__locations__schemas__LocationView"];
export type LocationType = Location["type"];
export type LocationCreate = components["schemas"]["LocationCreate"];

export const LOCATION_TYPES: LocationType[] = ["state", "lga", "ward", "community", "facility"];

export async function listSites(parentId: string | null): Promise<Location[]> {
  const page = parentId
    ? await unwrap(
        api.GET("/api/v1/locations/{location_id}/children", {
          params: { path: { location_id: parentId }, query: { page_size: 100 } },
        }),
      )
    : await unwrap(api.GET("/api/v1/locations", { params: { query: { type: "state", page_size: 100 } } }));
  return page.items;
}

export function getSite(id: string) {
  return unwrap(api.GET("/api/v1/locations/{location_id}", { params: { path: { location_id: id } } }));
}

export function getAncestors(id: string) {
  return unwrap(api.GET("/api/v1/locations/{location_id}/ancestors", { params: { path: { location_id: id } } }));
}

export function addSite(body: LocationCreate) {
  return unwrap(api.POST("/api/v1/locations", { body }));
}

export function renameSite(id: string, name: string) {
  return unwrap(api.PATCH("/api/v1/locations/{location_id}", { params: { path: { location_id: id } }, body: { name } }));
}

/** The types that may be offered under a parent: every level below it. The server decides. */
export function typesUnder(parent: Location | null): LocationType[] {
  if (!parent) return ["state"];
  return LOCATION_TYPES.slice(LOCATION_TYPES.indexOf(parent.type) + 1);
}
