import { QueryClient } from "@tanstack/react-query";
import { isApiError } from "../api/errors";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Reading again is safe; a refused request is not retried.
        retry: (count, error) =>
          count < 1 && isApiError(error) && (error.kind === "offline" || error.kind === "timeout"),
        // Some reads write an audit event (the transfer slip): never refetch behind the user's back.
        refetchOnWindowFocus: false,
        refetchOnReconnect: false,
        staleTime: 30_000,
      },
      // A POST or PATCH is never repeated automatically (no idempotency keys on the server).
      mutations: { retry: false },
    },
  });
}
