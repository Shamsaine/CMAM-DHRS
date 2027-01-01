import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { RouterProvider } from "react-router/dom";
import { onClear } from "../api/session";
import { WorkingSiteProvider } from "../features/shared/workingSite";
import { createQueryClient } from "./queryClient";
import { createRouter } from "./router";

export function App() {
  const [queryClient] = useState(createQueryClient);
  const [router] = useState(createRouter);
  // Sign-out (here or in another tab) clears every cached record.
  useEffect(() => onClear(() => queryClient.clear()), [queryClient]);
  return (
    <QueryClientProvider client={queryClient}>
      <WorkingSiteProvider>
        <RouterProvider router={router} />
      </WorkingSiteProvider>
    </QueryClientProvider>
  );
}
