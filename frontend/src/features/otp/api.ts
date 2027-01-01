import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type AdmissionCreate = components["schemas"]["OtpAdmissionCreate"];
export type AdmissionDetail = components["schemas"]["OtpAdmissionDetail"];
/** One of the four admission shapes; exit and transfers are absent when not visible. */
export type AdmissionAny = Awaited<ReturnType<typeof getAdmission>>;
export type Visit = components["schemas"]["OtpVisitView"];
export type VisitCreate = components["schemas"]["OtpVisitCreate"];
export type Attendance = components["schemas"]["OtpAttendance"];
export type Warnings = components["schemas"]["OtpWarnings"];
export type WarningItem = components["schemas"]["WarningItem"];
export type WfhLookup = components["schemas"]["WfhLookup"];
export type Guidance = components["schemas"]["OtpGuidance"];

export function getAdmission(id: string) {
  return unwrap(api.GET("/api/v1/otp/admissions/{admission_id}", { params: { path: { admission_id: id } } }));
}

export function createAdmission(body: AdmissionCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions", { body }));
}

/** Every visit of the admission, oldest first (the server's order), across pages. */
export async function listAllVisits(admissionId: string): Promise<Visit[]> {
  const visits: Visit[] = [];
  for (let page = 1; ; page += 1) {
    const result = await unwrap(
      api.GET("/api/v1/otp/admissions/{admission_id}/visits", {
        params: { path: { admission_id: admissionId }, query: { filters: {}, page, page_size: 100 } },
      }),
    );
    visits.push(...result.items);
    if (visits.length >= result.total || result.items.length === 0) return visits;
  }
}

export function getVisit(id: string) {
  return unwrap(api.GET("/api/v1/otp/visits/{visit_id}", { params: { path: { visit_id: id } } }));
}

export function recordVisit(admissionId: string, body: VisitCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/visits", { params: { path: { admission_id: admissionId } }, body }));
}

export function recordAbsence(admissionId: string, body: components["schemas"]["OtpAbsenceCreate"]) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/absences", { params: { path: { admission_id: admissionId } }, body }));
}

export function getAttendance(admissionId: string) {
  return unwrap(api.GET("/api/v1/otp/admissions/{admission_id}/attendance", { params: { path: { admission_id: admissionId } } }));
}

export function getWarnings(admissionId: string) {
  return unwrap(api.GET("/api/v1/otp/admissions/{admission_id}/warnings", { params: { path: { admission_id: admissionId } } }));
}

export function lookupWfh(query: { sex?: "male" | "female"; height_length_cm: string; weight_kg: string }) {
  return unwrap(api.GET("/api/v1/otp/weight-for-height", { params: { query } }));
}

export function readmissionGuidance() {
  return unwrap(api.GET("/api/v1/otp/guidance/readmission"));
}

export type VisitCorrection = components["schemas"]["OtpVisitCorrection"];
export type AdmissionCorrection = components["schemas"]["OtpAdmissionCorrection"];

export function correctVisit(id: string, body: VisitCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/visits/{visit_id}", { params: { path: { visit_id: id } }, body }));
}

export function correctAdmission(id: string, body: AdmissionCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/admissions/{admission_id}", { params: { path: { admission_id: id } }, body }));
}
