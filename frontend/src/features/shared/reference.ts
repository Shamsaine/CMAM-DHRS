import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type ReferenceValue = components["schemas"]["ValueView"];

/** Choices come from the reference-data API, in its order, with its labels. Never hard-coded. */
export async function loadReferenceSet(code: string): Promise<ReferenceValue[]> {
  const page = await unwrap(
    api.GET("/api/v1/reference-data/sets/{set_code}/values", {
      params: { path: { set_code: code }, query: { page_size: 100 } },
    }),
  );
  return page.items.filter((item) => item.is_active);
}

export function useReferenceSet(code: string) {
  return useQuery({
    queryKey: ["reference", code],
    queryFn: () => loadReferenceSet(code),
    staleTime: Infinity,
  });
}
