import { describe, expect, it } from "vitest";
import { ApiError } from "../api/errors";
import { conflictingKeys, correctionBody, isVersionConflict, resolvedBody } from "./corrections";

const VERSION = "2026-12-30T10:15:42.123456Z";

describe("correction body", () => {
  it("sends only the changed fields with the exact version string", () => {
    const body = correctionBody({ a: 1, b: "x", c: null }, { a: 1, b: "y", c: null }, VERSION);
    expect(body).toEqual({ b: "x", expected_updated_at: VERSION });
  });

  it("sends a cleared field as null", () => {
    expect(correctionBody({ note: null }, { note: "typed" }, VERSION)).toEqual({ note: null, expected_updated_at: VERSION });
  });

  it("returns null when nothing changed", () => {
    expect(correctionBody({ a: [1, 2] }, { a: [1, 2] }, VERSION)).toBeNull();
  });
});

describe("version conflicts", () => {
  it("knows every *_VERSION_CONFLICT code", () => {
    for (const code of ["OTP_VISIT_VERSION_CONFLICT", "OTP_EXIT_VERSION_CONFLICT", "TRANSFER_VERSION_CONFLICT", "OTP_HOME_VISIT_VERSION_CONFLICT"]) {
      expect(isVersionConflict(new ApiError({ kind: "conflict", status: 409, code }))).toBe(true);
    }
  });

  it("does not treat other conflicts as version conflicts", () => {
    expect(isVersionConflict(new ApiError({ kind: "conflict", status: 409, code: "OTP_HOME_VISIT_ALREADY_REQUESTED" }))).toBe(false);
    expect(isVersionConflict(null)).toBe(false);
  });
});

describe("field-by-field review", () => {
  const mine = { weight_kg: "7.2", muac_mm: 118, note: "a" };
  const latest = { weight_kg: "7.4", muac_mm: 118, note: "b", other: "kept" };

  it("lists the changed fields whose saved value is now different", () => {
    expect(conflictingKeys(mine, latest)).toEqual(["weight_kg", "note"]);
  });

  it("sends the fields kept as typed against the latest version, and leaves out the others", () => {
    expect(resolvedBody(mine, latest, ["weight_kg"], "v2")).toEqual({ weight_kg: "7.2", expected_updated_at: "v2" });
  });

  it("sends nothing when every field is kept as saved", () => {
    expect(resolvedBody(mine, latest, [], "v2")).toBeNull();
  });

  it("does not send a change that the saved record already has", () => {
    expect(resolvedBody({ a: 1, b: 2 }, { a: 5, b: 2 }, ["a", "b"], "v3")).toEqual({ a: 1, expected_updated_at: "v3" });
  });
});
