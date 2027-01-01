import { describe, expect, it } from "vitest";
import { ApiError } from "./errors";
import { saveState } from "./saveState";

const base = { isPending: false, isSuccess: false, isError: false, error: null };

describe("save states", () => {
  it("names each state once", () => {
    expect(saveState(base)).toBe("idle");
    expect(saveState({ ...base, isPending: true })).toBe("saving");
    expect(saveState({ ...base, isSuccess: true })).toBe("saved");
    expect(saveState({ ...base, isError: true, error: new ApiError({ kind: "offline", unconfirmed: true }) })).toBe("not_confirmed");
    expect(saveState({ ...base, isError: true, error: new ApiError({ kind: "invalid", status: 422 }) })).toBe("refused");
    expect(saveState({ ...base, isError: true, error: new Error("x") })).toBe("refused");
  });
});
