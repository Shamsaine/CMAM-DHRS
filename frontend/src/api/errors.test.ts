import { describe, expect, it } from "vitest";
import { errorSentence } from "../components/messages";
import { t } from "../text/en";
import { ApiError, errorFromBody, kindForStatus } from "./errors";

describe("every failure becomes one typed error", () => {
  it("maps status codes to kinds", () => {
    expect(kindForStatus(401)).toBe("unauthorised");
    expect(kindForStatus(403)).toBe("forbidden");
    expect(kindForStatus(404)).toBe("not_found");
    expect(kindForStatus(409)).toBe("conflict");
    expect(kindForStatus(422)).toBe("invalid");
    expect(kindForStatus(400)).toBe("invalid");
    expect(kindForStatus(429)).toBe("rate_limited");
    expect(kindForStatus(500)).toBe("server");
    expect(kindForStatus(503)).toBe("server");
  });

  it("keeps code, message, details, request id and Retry-After", () => {
    const error = errorFromBody(
      429,
      { error: { code: "AUTH_RATE_LIMITED", message: "Too many.", details: {}, request_id: "r1" } },
      new Headers({ "Retry-After": "120" }),
    );
    expect(error).toMatchObject({ kind: "rate_limited", code: "AUTH_RATE_LIMITED", serverMessage: "Too many.", requestId: "r1", retryAfterSeconds: 120 });
  });

  it("reads validation issues without messages", () => {
    const error = errorFromBody(422, { error: { code: "VALIDATION_ERROR", message: "Invalid.", details: { issues: [{ location: ["body", "muac_mm"], type: "int_type" }] }, request_id: "r2" } });
    expect(error.issues).toEqual([{ location: ["body", "muac_mm"], type: "int_type" }]);
  });

  it("says plainly that an unconfirmed save is unknown, not failed", () => {
    expect(errorSentence(new ApiError({ kind: "offline", unconfirmed: true }))).toBe(t.errors.notConfirmed);
    expect(errorSentence(new ApiError({ kind: "offline" }))).toBe(t.errors.offline);
  });

  it("uses our text for a known code, the server's message otherwise", () => {
    expect(errorSentence(new ApiError({ kind: "conflict", code: "OTP_VISIT_DATE_TAKEN", serverMessage: "x" }))).toBe(t.errors.codes.OTP_VISIT_DATE_TAKEN);
    expect(errorSentence(new ApiError({ kind: "conflict", code: "SOMETHING_NEW", serverMessage: "Server words." }))).toBe("Server words.");
  });
});
