import { describe, expect, it } from "vitest";
import { hasPermission } from "./permissions";

const scope = (permissions: string[]) => ({
  assignment_id: "a",
  location: { id: "l", type: "facility", name: "Site", code: null } as never,
  role: { code: "r", name: "R" },
  permissions,
});

describe("a permission counts when global or held in any location scope", () => {
  it("global", () => {
    expect(hasPermission({ user_id: "u", global_roles: [], permissions: ["patients.read"], location_scopes: [] }, "patients.read")).toBe(true);
  });
  it("in a scope", () => {
    expect(hasPermission({ user_id: "u", global_roles: [], permissions: [], location_scopes: [scope(["otp.visits.create"])] }, "otp.visits.create")).toBe(true);
  });
  it("not held, or not loaded", () => {
    expect(hasPermission({ user_id: "u", global_roles: [], permissions: ["patients.read"], location_scopes: [scope([])] }, "locations.manage")).toBe(false);
    expect(hasPermission(undefined, "patients.read")).toBe(false);
  });
});
