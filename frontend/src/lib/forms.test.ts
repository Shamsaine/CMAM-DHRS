import { describe, expect, it } from "vitest";
import { changedFields, choice, decimal, fromTriState, integer, muac, text, triState } from "./forms";

describe("blank, zero, false, null and unchanged stay different", () => {
  it("blank text and choices become null, never an empty string", () => {
    expect(text("")).toBeNull();
    expect(text("   ")).toBeNull();
    expect(text(" Ade ")).toBe("Ade");
    expect(choice("")).toBeNull();
    expect(choice("no_oedema")).toBe("no_oedema");
  });

  it("zero stays zero and blank stays null", () => {
    expect(integer("0")).toBe(0);
    expect(integer("")).toBeNull();
    expect(decimal("0", 3)).toBe("0");
    expect(decimal("", 3)).toBeNull();
    expect(muac("")).toBeNull();
    expect(muac("0")).toBe(0);
  });

  it("three-state fields: yes, no and not recorded", () => {
    expect(triState("yes")).toBe(true);
    expect(triState("no")).toBe(false);
    expect(triState("")).toBeNull();
    expect(fromTriState(false)).toBe("no");
    expect(fromTriState(null)).toBe("");
  });

  it("a correction contains only what changed; null clears, absent keeps", () => {
    const current = { weight_kg: "6.400", muac_mm: 114, oedema: null, examiner_name: "AB" };
    const next = { weight_kg: "6.400", muac_mm: 0, oedema: null, examiner_name: null };
    expect(changedFields(next, current)).toEqual({ muac_mm: 0, examiner_name: null });
  });

  it("refuses values the form should have stopped", () => {
    expect(() => integer("1.5")).toThrow();
    expect(() => muac("11.4")).toThrow();
    expect(() => decimal("6.4567", 3)).toThrow();
  });
});
