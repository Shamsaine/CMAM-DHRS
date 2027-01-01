import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type Treatment = components["schemas"]["OtpTreatmentView"];
export type TreatmentDetail = components["schemas"]["OtpTreatmentDetail"];
export type TreatmentCreate = components["schemas"]["OtpTreatmentCreate"];
export type TreatmentCorrection = components["schemas"]["OtpTreatmentCorrection"];

/** Every medicine record of the admission, oldest first, and whether HIV records may be seen. */
export async function listAllTreatments(admissionId: string): Promise<{ items: Treatment[]; hivVisible: boolean }> {
  const items: Treatment[] = [];
  for (let page = 1; ; page += 1) {
    const result = await unwrap(
      api.GET("/api/v1/otp/admissions/{admission_id}/treatments", {
        params: { path: { admission_id: admissionId }, query: { filters: {}, page, page_size: 100 } },
      }),
    );
    items.push(...result.items);
    if (items.length >= result.total || result.items.length === 0) return { items, hivVisible: result.hiv_status_visible };
  }
}

export function getTreatment(id: string) {
  return unwrap(api.GET("/api/v1/otp/treatments/{treatment_id}", { params: { path: { treatment_id: id } } }));
}

export function recordTreatment(admissionId: string, body: TreatmentCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/treatments", { params: { path: { admission_id: admissionId } }, body }));
}

export function correctTreatment(id: string, body: TreatmentCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/treatments/{treatment_id}", { params: { path: { treatment_id: id } }, body }));
}
