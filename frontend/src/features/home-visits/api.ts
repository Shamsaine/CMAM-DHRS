import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type HomeVisit = components["schemas"]["OtpHomeVisitDetail"];
export type HomeVisitCreate = components["schemas"]["OtpHomeVisitCreate"];
export type HomeVisitCorrection = components["schemas"]["OtpHomeVisitCorrection"];
export type HomeVisitResult = components["schemas"]["OtpHomeVisitResult"];
export type HomeVisitFilters = components["schemas"]["OtpHomeVisitFilters"];

export type HomeVisitItem = components["schemas"]["OtpHomeVisitListItem"];

export async function listAdmissionHomeVisits(admissionId: string): Promise<HomeVisitItem[]> {
  const items: HomeVisitItem[] = [];
  for (let page = 1; ; page += 1) {
    const result = await unwrap(
      api.GET("/api/v1/otp/admissions/{admission_id}/home-visits", { params: { path: { admission_id: admissionId }, query: { page, page_size: 100 } } }),
    );
    items.push(...result.items);
    if (items.length >= result.total || result.items.length === 0) return items;
  }
}

export function listHomeVisits(filters: HomeVisitFilters, page: number) {
  return unwrap(api.GET("/api/v1/otp/home-visits", { params: { query: { filters, page, page_size: 25 } } }));
}

export function getHomeVisit(id: string) {
  return unwrap(api.GET("/api/v1/otp/home-visits/{home_visit_id}", { params: { path: { home_visit_id: id } } }));
}

export function requestHomeVisit(admissionId: string, body: HomeVisitCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/home-visits", { params: { path: { admission_id: admissionId } }, body }));
}

export function recordHomeVisitResult(id: string, body: HomeVisitResult) {
  return unwrap(api.POST("/api/v1/otp/home-visits/{home_visit_id}/result", { params: { path: { home_visit_id: id } }, body }));
}

export function cancelHomeVisit(id: string, body: components["schemas"]["OtpHomeVisitCancel"]) {
  return unwrap(api.POST("/api/v1/otp/home-visits/{home_visit_id}/cancel", { params: { path: { home_visit_id: id } }, body }));
}

export function correctHomeVisit(id: string, body: HomeVisitCorrection) {
  return unwrap(api.PATCH("/api/v1/otp/home-visits/{home_visit_id}", { params: { path: { home_visit_id: id } }, body }));
}
