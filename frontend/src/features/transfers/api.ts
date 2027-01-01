import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type TransferSlip = components["schemas"]["TransferSlip"];
export type TransferListItem = components["schemas"]["TransferListItem"];
export type TransferCreate = components["schemas"]["OtpTransferCreate"];
export type RefusalCreate = components["schemas"]["TransferRefusalCreate"];
export type ReturnCreate = components["schemas"]["ReturnToOtpCreate"];
export type TransferCorrection = components["schemas"]["TransferCorrection"];
export type InboundAdmission = components["schemas"]["InboundOtpAdmissionCreate"];
export type TransferStatus = TransferSlip["status"];
export type TransferFilters = components["schemas"]["TransferFilters"];

export function listTransfers(filters: TransferFilters, page: number, pageSize = 25) {
  return unwrap(api.GET("/api/v1/transfers", { params: { query: { filters, page, page_size: pageSize } } }));
}

/**
 * GET /transfers cannot be filtered by site: every page is loaded, then the browser filters by
 * origin or destination. The caller must not present a count of one page as a total.
 */
export async function listAllTransfers(filters: TransferFilters): Promise<TransferListItem[]> {
  const items: TransferListItem[] = [];
  for (let page = 1; ; page += 1) {
    const result = await listTransfers(filters, page, 100);
    items.push(...result.items);
    if (items.length >= result.total || result.items.length === 0) return items;
  }
}

/** Opening a slip can write an audit event: read it only when the user opens it. */
export function getTransfer(id: string) {
  return unwrap(api.GET("/api/v1/transfers/{transfer_id}", { params: { path: { transfer_id: id } } }));
}

export function recordTransfer(admissionId: string, body: TransferCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/transfers", { params: { path: { admission_id: admissionId } }, body }));
}

export function recordRefusal(admissionId: string, body: RefusalCreate) {
  return unwrap(api.POST("/api/v1/otp/admissions/{admission_id}/transfer-refusals", { params: { path: { admission_id: admissionId } }, body }));
}

export function recordReturnToOtp(transferId: string, body: ReturnCreate) {
  return unwrap(api.POST("/api/v1/transfers/{transfer_id}/return-to-otp", { params: { path: { transfer_id: transferId } }, body }));
}

export function receiveIntoOtp(transferId: string, body: InboundAdmission) {
  return unwrap(api.POST("/api/v1/transfers/{transfer_id}/otp-admission", { params: { path: { transfer_id: transferId } }, body }));
}

export function recordArrival(transferId: string, arrivedOn: string) {
  return unwrap(api.POST("/api/v1/transfers/{transfer_id}/arrival", { params: { path: { transfer_id: transferId } }, body: { arrived_on: arrivedOn } }));
}

export function recordNotArrived(transferId: string, recordedOn: string | null) {
  return unwrap(api.POST("/api/v1/transfers/{transfer_id}/not-arrived", { params: { path: { transfer_id: transferId } }, body: { recorded_on: recordedOn } }));
}

export function recordDeathInTransit(transferId: string, body: components["schemas"]["DeathInTransitRecord"]) {
  return unwrap(api.POST("/api/v1/transfers/{transfer_id}/death-in-transit", { params: { path: { transfer_id: transferId } }, body }));
}

export function cancelTransfer(transferId: string, body: components["schemas"]["CancellationRecord"]) {
  return unwrap(api.POST("/api/v1/transfers/{transfer_id}/cancel", { params: { path: { transfer_id: transferId } }, body }));
}

export function correctTransfer(transferId: string, body: TransferCorrection) {
  return unwrap(api.PATCH("/api/v1/transfers/{transfer_id}", { params: { path: { transfer_id: transferId } }, body }));
}

export function transferGuidance() {
  return unwrap(api.GET("/api/v1/otp/guidance/transfer"));
}
