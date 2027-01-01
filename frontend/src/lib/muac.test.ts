import { describe, expect, it } from "vitest";
import { parseMuacMm } from "./muac";

describe("MUAC is typed in whole millimetres (P50)", () => {
  it("accepts whole millimetres as a JSON integer", () => {
    expect(parseMuacMm("114")).toEqual({ ok: true, value: 114 });
    expect(parseMuacMm(" 98 ")).toEqual({ ok: true, value: 98 });
  });
  it("refuses centimetres instead of converting them", () => {
    expect(parseMuacMm("11.4")).toEqual({ ok: false });
    expect(parseMuacMm("11,4")).toEqual({ ok: false });
  });
  it("keeps a blank blank", () => {
    expect(parseMuacMm("")).toBeNull();
  });
  it("refuses anything else", () => {
    expect(parseMuacMm("-1")).toEqual({ ok: false });
    expect(parseMuacMm("12a")).toEqual({ ok: false });
  });
});
