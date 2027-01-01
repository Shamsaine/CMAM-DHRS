import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { refreshOtpRecord } from "./refresh";

describe("refreshing the OTP record after a save", () => {
  it("fetches the parts no screen shows at the moment, and waits for them", async () => {
    const client = new QueryClient();
    let answer = "17 Dec";
    await client.prefetchQuery({ queryKey: ["otp", "a1", "attendance"], queryFn: () => answer });
    await client.prefetchQuery({ queryKey: ["otp", "other", "attendance"], queryFn: () => "untouched" });
    answer = "24 Dec";
    await refreshOtpRecord(client, "a1");
    expect(client.getQueryData(["otp", "a1", "attendance"])).toBe("24 Dec");
    expect(client.getQueryData(["otp", "other", "attendance"])).toBe("untouched");
  });

  it("does not throw when a reload fails", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    let fail = false;
    await client.prefetchQuery({ queryKey: ["otp", "a1", "visits"], queryFn: () => { if (fail) throw new Error("offline"); return []; } });
    fail = true;
    await expect(refreshOtpRecord(client, "a1")).resolves.toBeUndefined();
  });
});
