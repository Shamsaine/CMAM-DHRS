import { api, unwrap } from "../../api/client";
import { isApiError } from "../../api/errors";
import type { components } from "../../api/schema";

/** With HIV fields only when hiv_status_visible is true; the keys are absent otherwise. */
export type Assessment = components["schemas"]["OtpAssessmentViewWithHiv"] | components["schemas"]["OtpAssessmentView"];
export type AssessmentCreate = components["schemas"]["OtpAssessmentCreate"];
export type AssessmentCorrection = components["schemas"]["OtpAssessmentCorrection"];

/** The assessment, or null when none is recorded (404 is the normal empty state). */
export async function getAssessment(admissionId: string): Promise<Assessment | null> {
  try {
    return await unwrap(api.GET("/api/v1/otp/admissions/{admission_id}/assessment", { params: { path: { admission_id: admissionId } } }));
  } catch (error) {
    if (isApiError(error) && error.code === "OTP_ASSESSMENT_NOT_FOUND") return null;
    throw error;
  }
}

export function recordAssessment(admissionId: string, body: AssessmentCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/assessment", { params: { path: { admission_id: admissionId } }, body }));
}

export function correctAssessment(admissionId: string, body: AssessmentCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/admissions/{admission_id}/assessment", { params: { path: { admission_id: admissionId } }, body }));
}
