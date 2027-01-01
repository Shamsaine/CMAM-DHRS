import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../api/client";
import { hasPermission } from "../../lib/permissions";

export function useAccess() {
  const query = useQuery({
    queryKey: ["access", "me"],
    queryFn: () => unwrap(api.GET("/api/v1/access/me")),
    staleTime: 5 * 60_000,
  });
  return { ...query, can: (code: string) => hasPermission(query.data, code) };
}
