import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { useMutation } from "./mutation";

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useMutation (one save at a time)", () => {
  it("ignores a second save sent before the first has finished", async () => {
    let calls = 0;
    let finish: () => void = () => {};
    const { result } = renderHook(
      () => useMutation({ mutationFn: () => new Promise<void>((resolve) => { calls += 1; finish = resolve; }) }),
      { wrapper },
    );
    act(() => {
      result.current.mutate();
      result.current.mutate();
    });
    await waitFor(() => expect(calls).toBe(1));
    act(() => finish());
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(calls).toBe(1);
  });

  it("allows another save once the first has failed, and still calls the caller's onSettled", async () => {
    let calls = 0;
    let settled = 0;
    const { result } = renderHook(
      () => useMutation({ mutationFn: () => { calls += 1; return Promise.reject(new Error("refused")); } }),
      { wrapper },
    );
    act(() => result.current.mutate(undefined, { onSettled: () => { settled += 1; } }));
    await waitFor(() => expect(result.current.isError).toBe(true));
    act(() => result.current.mutate());
    await waitFor(() => expect(calls).toBe(2));
    expect(settled).toBe(1);
  });
});
