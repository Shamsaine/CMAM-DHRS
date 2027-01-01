import { api, unwrap } from "../../api/client";
import { isApiError } from "../../api/errors";
import type { components } from "../../api/schema";

export type Exit = components["schemas"]["OtpExitDetail"];
export type ExitCreate = components["schemas"]["OtpExitCreate"];
export type ExitCorrection = components["schemas"]["OtpExitCorrection"];
export type DeathReport = components["schemas"]["OtpExitFollowUpReportView"];
export type DeathReportCreate = components["schemas"]["OtpDeathReportCreate"];
export type DeathReportCorrection = components["schemas"]["OtpDeathReportCorrection"];
export type Defaulter = components["schemas"]["OtpDefaulterItem"];
export type DefaulterFilters = components["schemas"]["OtpDefaulterFilters"];

/** The exit of an admission, or null when none is recorded (404 is the normal empty state). */
export async function getExit(admissionId: string): Promise<Exit | null> {
  try {
    return await unwrap(api.GET("/api/v1/otp/admissions/{admission_id}/exit", { params: { path: { admission_id: admissionId } } }));
  } catch (error) {
    if (isApiError(error) && error.code === "OTP_EXIT_NOT_FOUND") return null;
    throw error;
  }
}

export function getExitById(exitId: string) {
  return unwrap(api.GET("/api/v1/otp/exits/{exit_id}", { params: { path: { exit_id: exitId } } }));
}

export function recordExit(admissionId: string, body: ExitCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/exit", { params: { path: { admission_id: admissionId } }, body }));
}

export function correctExit(exitId: string, body: ExitCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/exits/{exit_id}", { params: { path: { exit_id: exitId } }, body }));
}

export function recordDeathReport(exitId: string, body: DeathReportCreate) {
  return unwrap(api.POST("/api/v1/otp/exits/{exit_id}/death-report", { params: { path: { exit_id: exitId } }, body }));
}

export function correctDeathReport(exitId: string, body: DeathReportCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/exits/{exit_id}/death-report", { params: { path: { exit_id: exitId } }, body }));
}

export function withdrawDeathReport(exitId: string, body: components["schemas"]["OtpDeathReportWithdrawal"]) {
  return unwrap(api.POST("/api/v1/otp/exits/{exit_id}/death-report/withdraw", { params: { path: { exit_id: exitId } }, body }));
}

export function exitGuidance() {
  return unwrap(api.GET("/api/v1/otp/guidance/exit"));
}

export function listDefaulters(filters: DefaulterFilters, page: number) {
  return unwrap(api.GET("/api/v1/otp/defaulters", { params: { query: { filters, page, page_size: 25 } } }));
}
