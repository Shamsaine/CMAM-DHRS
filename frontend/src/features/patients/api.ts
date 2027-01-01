import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type PatientSummary = components["schemas"]["PatientSummary"];
export type PatientDetail = components["schemas"]["PatientDetail"];
export type PatientCreate = components["schemas"]["PatientCreate"];
export type DuplicateResult = components["schemas"]["DuplicateResult"];
export type HistoryItem = components["schemas"]["OtpAdmissionHistoryItem"];

export function searchByName(q: string, page = 1) {
  return unwrap(api.GET("/api/v1/patients", { params: { query: { filters: { q }, page, page_size: 25 } } }));
}

/** A registration number is found only by exact match on the OTP admissions. */
export function searchByRegistrationNumber(number: string) {
  return unwrap(
    api.GET("/api/v1/otp/admissions", {
      params: { query: { filters: { otp_registration_number: number }, page_size: 25 } },
    }),
  );
}

export function getPatient(id: string) {
  return unwrap(api.GET("/api/v1/patients/{patient_id}", { params: { path: { patient_id: id } } }));
}

export function registerPatient(body: PatientCreate) {
  return unwrap(api.POST("/api/v1/patients", { body }));
}

export function admissionsHistory(patientId: string) {
  return unwrap(
    api.GET("/api/v1/otp/patients/{patient_id}/admissions-history", {
      params: { path: { patient_id: patientId }, query: { page_size: 100 } },
    }),
  );
}

export function fullName(person: { first_name: string; middle_name?: string | null; last_name: string }): string {
  return [person.first_name, person.middle_name, person.last_name].filter(Boolean).join(" ");
}

export type PatientPatch = components["schemas"]["PatientPatch"];
export type CaregiverLink = components["schemas"]["CaregiverRelationshipView"];
export type Episode = components["schemas"]["EpisodeSummary"];
export type EpisodeDetail = components["schemas"]["EpisodeDetail"];

export function updatePatient(id: string, body: PatientPatch) {
  return unwrap(api.PATCH("/api/v1/patients/{patient_id}", { params: { path: { patient_id: id } }, body }));
}

export async function listCaregivers(patientId: string): Promise<CaregiverLink[]> {
  const page = await unwrap(
    api.GET("/api/v1/patients/{patient_id}/caregivers", { params: { path: { patient_id: patientId }, query: { include_ended: true, page_size: 100 } } }),
  );
  return page.items;
}

export function addCaregiver(patientId: string, body: components["schemas"]["CaregiverAdd"]) {
  return unwrap(api.POST("/api/v1/patients/{patient_id}/caregivers", { params: { path: { patient_id: patientId } }, body }));
}

export function updateCaregiver(patientId: string, caregiverId: string, body: components["schemas"]["CaregiverPatch"]) {
  return unwrap(api.PATCH("/api/v1/patients/{patient_id}/caregivers/{caregiver_id}", { params: { path: { patient_id: patientId, caregiver_id: caregiverId } }, body }));
}

export function makePrimaryCaregiver(patientId: string, caregiverId: string) {
  return unwrap(api.POST("/api/v1/patients/{patient_id}/caregivers/{caregiver_id}/make-primary", { params: { path: { patient_id: patientId, caregiver_id: caregiverId } } }));
}

export function endCaregiver(patientId: string, caregiverId: string, reason: string) {
  return unwrap(api.POST("/api/v1/patients/{patient_id}/caregivers/{caregiver_id}/end", { params: { path: { patient_id: patientId, caregiver_id: caregiverId } }, body: { reason } }));
}

export async function listEpisodes(patientId: string): Promise<EpisodeDetail[]> {
  const page = await unwrap(api.GET("/api/v1/patients/{patient_id}/cmam-episodes", { params: { path: { patient_id: patientId }, query: { page_size: 100 } } }));
  return Promise.all(page.items.map((episode) => unwrap(api.GET("/api/v1/cmam/episodes/{episode_id}", { params: { path: { episode_id: episode.id } } }))));
}

export function closeEpisode(episodeId: string, closedOn: string) {
  return unwrap(api.POST("/api/v1/cmam/episodes/{episode_id}/close", { params: { path: { episode_id: episodeId } }, body: { closed_on: closedOn } }));
}
