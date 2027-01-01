import { describe, expect, it } from "vitest";
import { displayDecimal, mmToCm, parseDecimal, subtractDecimal } from "./decimals";

describe("decimals travel as strings", () => {
  it("shows server decimals without rounding, only dropping trailing zeros", () => {
    expect(displayDecimal("6.400")).toBe("6.4");
    expect(displayDecimal("7.000")).toBe("7");
    expect(displayDecimal("0.125")).toBe("0.125");
    expect(displayDecimal("10")).toBe("10");
    expect(displayDecimal(null)).toBe("");
  });

  it("reads a typed decimal as a string, never a float", () => {
    expect(parseDecimal("6.4", 3)).toEqual({ ok: true, value: "6.4", usedComma: false });
    expect(parseDecimal("0.1", 3)).toEqual({ ok: true, value: "0.1", usedComma: false });
    expect(parseDecimal("  ", 3)).toBeNull();
  });

  it("accepts a comma as the decimal point and says so", () => {
    expect(parseDecimal("6,4", 3)).toEqual({ ok: true, value: "6.4", usedComma: true });
  });

  it("refuses too many decimals and non-numbers", () => {
    expect(parseDecimal("6.4567", 3)).toEqual({ ok: false, reason: "decimals" });
    expect(parseDecimal("6.4.1", 3)).toEqual({ ok: false, reason: "number" });
    expect(parseDecimal("abc", 3)).toEqual({ ok: false, reason: "number" });
    expect(parseDecimal("1e3", 3)).toEqual({ ok: false, reason: "number" });
  });

  it("subtracts exactly, where floating point would not", () => {
    expect(subtractDecimal("6.3", "6.1")).toBe("+0.2"); // 6.3 - 6.1 = 0.19999999999999973 in floats
    expect(subtractDecimal("6.100", "6.25")).toBe("-0.15");
    expect(subtractDecimal("7", "7.000")).toBe("0");
    expect(subtractDecimal("10.05", "9.9")).toBe("+0.15");
  });

  it("moves the decimal point for mm to cm", () => {
    expect(mmToCm(114)).toBe("11.4");
    expect(mmToCm(120)).toBe("12");
    expect(mmToCm(5)).toBe("0.5");
  });
});
