// Form values -> request, for every Part B screen. Invented values only.
import { describe, expect, it } from "vitest";
import { assessmentSpecs, toAssessmentRequest } from "./assessment/AssessmentPage";
import { toDefaulterFilters } from "./defaulters/DefaultersPage";
import { toExitRequest } from "./exits/ExitPage";
import { toFollowUpFilters } from "./follow-up/FollowUpPage";
import { emptyHomeVisit, toHomeVisitCorrection, toHomeVisitCreate } from "./home-visits/HomeVisitPages";
import type { AdmissionAny, Visit } from "./otp/api";
import { admissionAsCorrection, toAdmissionCorrection } from "./otp/AdmissionCorrectPage";
import type { PatientDetail } from "./patients/api";
import { caregiverChanges } from "./patients/Caregivers";
import { canClose } from "./patients/Episodes";
import { toPatientPatch } from "./patients/PatientEditPage";
import { toInboundRequest } from "./transfers/ReceivePage";
import { emptyTransfer, toTransferRequest, type TransferValues } from "./transfers/TransferForm";
import { slipActions } from "./transfers/TransferPages";
import { isHivMedication } from "./treatments/hiv";
import { toTreatmentRequest } from "./treatments/TreatmentsPage";
import { fromVisit, toVisitCreate } from "./visits/VisitNewPage";

const HIV_KEYS = ["hiv_test_date", "hiv_test_result_code", "on_art", "on_cotrimoxazole_prophylaxis"];

describe("assessment", () => {
  it("leaves the HIV keys out entirely when they may not be seen", () => {
    const body = toAssessmentRequest({ diarrhoea: "yes", on_art: "yes" }, false) as Record<string, unknown>;
    for (const key of HIV_KEYS) expect(key in body).toBe(false);
    expect(body.diarrhoea).toBe(true);
  });

  it("sends the HIV keys when they may be seen", () => {
    const body = toAssessmentRequest({ on_art: "no", hiv_test_date: "2026-12-01" }, true) as Record<string, unknown>;
    expect(body.on_art).toBe(false);
    expect(body.hiv_test_date).toBe("2026-12-01");
    expect(body.on_cotrimoxazole_prophylaxis).toBeNull();
  });

  it("has every HIV spec only in the HIV specs", () => {
    expect(assessmentSpecs(false).map((spec) => spec.name).filter((name) => HIV_KEYS.includes(name))).toEqual([]);
    expect(assessmentSpecs(true).map((spec) => spec.name).filter((name) => HIV_KEYS.includes(name))).toEqual(HIV_KEYS);
  });

  it("sends blank as null, never a default", () => {
    const body = toAssessmentRequest({}, false) as Record<string, unknown>;
    expect(Object.values(body).every((value) => value === null)).toBe(true);
  });
});

describe("medicines", () => {
  const base = { given_on: "2026-12-20", timing_code: "", dosage_as_recorded: " 1 tab ", drug_name: "Invented syrup", otp_follow_up_visit_id: "" };

  it("sends the drug name only with the 'other' medicine", () => {
    expect(toTreatmentRequest({ ...base, medication_code: "amoxicillin" }).drug_name).toBeNull();
    expect(toTreatmentRequest({ ...base, medication_code: "other" }).drug_name).toBe("Invented syrup");
  });

  it("trims text and sends blank choices as null", () => {
    const body = toTreatmentRequest({ ...base, medication_code: "amoxicillin" });
    expect(body.dosage_as_recorded).toBe("1 tab");
    expect(body.timing_code).toBeNull();
    expect(body.otp_follow_up_visit_id).toBeNull();
  });

  it("knows the two HIV medicine codes", () => {
    expect(isHivMedication("art")).toBe(true);
    expect(isHivMedication("cotrimoxazole_prophylaxis")).toBe(true);
    expect(isHivMedication("amoxicillin")).toBe(false);
  });
});

describe("exit", () => {
  const typed = {
    exit_date: "2026-12-28",
    discharge_rutf_sachets: "",
    referred_to_sfp: "",
    final_visit_id: "",
    cause_of_death_as_recorded: "typed by mistake",
    default_reason_as_recorded: "moved away",
    defaulter_confirmed_on: "2026-12-29",
  };

  it("sends a defaulter's own fields and nulls the death field", () => {
    const body = toExitRequest({ ...typed, exit_category_code: "defaulter" }) as Record<string, unknown>;
    expect(body.default_reason_as_recorded).toBe("moved away");
    expect(body.defaulter_confirmed_on).toBe("2026-12-29");
    expect(body.cause_of_death_as_recorded).toBeNull();
  });

  it("nulls every category field for recovered", () => {
    const body = toExitRequest({ ...typed, exit_category_code: "recovered" }) as Record<string, unknown>;
    expect(body.cause_of_death_as_recorded).toBeNull();
    expect(body.default_reason_as_recorded).toBeNull();
    expect(body.defaulter_confirmed_on).toBeNull();
    expect(body.exit_category_code).toBe("recovered");
    expect(body.final_visit_id).toBeNull();
  });

  it("sends the cause of death only for died", () => {
    const body = toExitRequest({ ...typed, exit_category_code: "died" }) as Record<string, unknown>;
    expect(body.cause_of_death_as_recorded).toBe("typed by mistake");
    expect(body.default_reason_as_recorded).toBeNull();
  });
});

describe("home visit", () => {
  const values = { ...emptyHomeVisit(), requested_on: "2026-12-20", reason_codes: ["absent"], visited_on: "2026-12-21", visited_by_name_as_recorded: "Amina CHW", child_status: "alive" };

  it("a request carries no result fields", () => {
    const body = toHomeVisitCreate(values, false) as Record<string, unknown>;
    expect(body.requested_on).toBe("2026-12-20");
    expect(body.reason_codes).toEqual(["absent"]);
    for (const key of ["visited_on", "visited_by_name_as_recorded", "child_status", "absence_reason_codes"]) expect(key in body).toBe(false);
  });

  it("a visit already made carries the result", () => {
    const body = toHomeVisitCreate(values, true) as Record<string, unknown>;
    expect(body.visited_on).toBe("2026-12-21");
    expect(body.child_status).toBe("alive");
    expect(body.absence_reason_codes).toEqual([]);
  });

  it("a correction carries only the parts of its status", () => {
    expect("visited_on" in toHomeVisitCorrection(values, "requested")).toBe(false);
    expect("cancelled_on" in toHomeVisitCorrection(values, "completed")).toBe(false);
    expect("cancelled_on" in toHomeVisitCorrection(values, "cancelled")).toBe(true);
  });
});

describe("transfer", () => {
  const filled = (changes: Partial<TransferValues>): TransferValues => ({ ...emptyTransfer(), transfer_date: "2026-12-22", ...changes });

  it("sends exactly one destination: a registered site", () => {
    const body = toTransferRequest(filled({ destination_mode: "registered", destination_location_id: "site-1", destination_name_as_recorded: "left over" }), "to_inpatient");
    expect(body.destination_location_id).toBe("site-1");
    expect(body.destination_name_as_recorded).toBeNull();
    expect(body.to_component_code).toBe("inpatient_care");
  });

  it("sends exactly one destination: a written name", () => {
    const body = toTransferRequest(filled({ destination_mode: "written", destination_location_id: "site-1", destination_name_as_recorded: " Invented SC " }), "to_inpatient");
    expect(body.destination_location_id).toBeNull();
    expect(body.destination_name_as_recorded).toBe("Invented SC");
  });

  it("sends the other reason only when 'other' is ticked", () => {
    expect(toTransferRequest(filled({ reason_codes: ["medical_complication"], other_reason_as_recorded: "typed" }), "to_inpatient").other_reason_as_recorded).toBeNull();
    expect(toTransferRequest(filled({ reason_codes: ["other"], other_reason_as_recorded: "typed" }), "to_inpatient").other_reason_as_recorded).toBe("typed");
  });

  it("an OTP to OTP transfer has no reason list: the written reason is sent", () => {
    const body = toTransferRequest(filled({ reason_codes: ["left over"], other_reason_as_recorded: "moved village" }), "to_otp");
    expect(body.reason_codes).toEqual([]);
    expect(body.other_reason_as_recorded).toBe("moved village");
    expect(body.to_component_code).toBe("outpatient_care");
  });

  it("a refusal carries the refusal reason", () => {
    expect(toTransferRequest(filled({ refusal_reason_as_recorded: " no transport " }), "refusal").refusal_reason_as_recorded).toBe("no transport");
  });

  it("offers the actions the slip allows", () => {
    const toSc = { status: "pending" as const, from_component_code: "outpatient_care", to_component_code: "inpatient_care", destination: null, parent_transfer_id: null };
    expect(slipActions(toSc)).toEqual({ receive: false, arrival: true, notArrived: true, death: true, cancel: true, returnToOtp: false });
    expect(slipActions({ ...toSc, status: "not_arrived" }).notArrived).toBe(false);
    expect(slipActions({ ...toSc, status: "arrived" }).returnToOtp).toBe(true);
    const toOtp = { ...toSc, to_component_code: "outpatient_care", destination: { registered: true } } as Parameters<typeof slipActions>[0];
    expect(slipActions(toOtp).receive).toBe(true);
    expect(slipActions(toOtp).arrival).toBe(false);
  });

  it("receiving sends no entry type: the server fills it", () => {
    const body = toInboundRequest({ admission_date: "2026-12-23", muac_mm: "112" }) as Record<string, unknown>;
    expect("entry_category_code" in body).toBe(false);
    expect("entry_subtype_code" in body).toBe(false);
    expect(body.muac_mm).toBe(112);
    expect(body.admission_criterion_muac).toBe(false);
  });
});

describe("lists", () => {
  it("follow-up filters leave blanks out and never suggest a number", () => {
    expect(toFollowUpFilters({ site: "", minAbsences: "", lastAttendedBefore: "", openHomeVisit: "" })).toEqual({
      service_location_id: null,
      min_recorded_consecutive_absences: null,
      last_attended_before: null,
      has_open_home_visit: null,
    });
    expect(toFollowUpFilters({ site: "s1", minAbsences: "2", lastAttendedBefore: "2026-12-01", openHomeVisit: "no" })).toEqual({
      service_location_id: "s1",
      min_recorded_consecutive_absences: 2,
      last_attended_before: "2026-12-01",
      has_open_home_visit: false,
    });
    expect(toFollowUpFilters({ site: "", minAbsences: "two", lastAttendedBefore: "1/12/2026", openHomeVisit: "" }).min_recorded_consecutive_absences).toBeNull();
  });

  it("defaulter filters", () => {
    expect(toDefaulterFilters({ site: "", exitFrom: "2026-11-01", exitTo: "", confirmation: "unconfirmed", deathReported: "yes" })).toEqual({
      service_location_id: null,
      exit_date_from: "2026-11-01",
      exit_date_to: null,
      confirmation: "unconfirmed",
      death_reported: true,
    });
  });
});

describe("child record", () => {
  const patient = { first_name: "Aisha", middle_name: null, last_name: "Bello", sex: { code: "female", label: "Female" }, date_of_birth: "2025-06-01" } as unknown as PatientDetail;

  it("the patient PATCH carries only the changes", () => {
    expect(toPatientPatch({ first_name: "Aishat", middle_name: "", last_name: "Bello", sex_code: "female", date_of_birth: "2025-06-01" }, patient)).toEqual({ first_name: "Aishat" });
  });

  it("a cleared optional field is sent as null", () => {
    expect(toPatientPatch({ first_name: "Aisha", middle_name: "", last_name: "Bello", sex_code: "female", date_of_birth: "" }, patient)).toEqual({ date_of_birth: null });
  });

  it("caregiver changes only", () => {
    const current = { id: "c1", first_name: "Hauwa", middle_name: null, last_name: "Bello", phone_number: "08000000001" } as Parameters<typeof caregiverChanges>[1];
    expect(caregiverChanges({ first_name: "Hauwa", middle_name: "", last_name: "Bello", phone_number: "08000000002" }, current)).toEqual({ phone_number: "08000000002" });
  });

  it("an episode can be closed only when open with no active care", () => {
    expect(canClose({ status: "open", active_enrollment_count: 0 })).toBe(true);
    expect(canClose({ status: "open", active_enrollment_count: 1 })).toBe(false);
    expect(canClose({ status: "closed", active_enrollment_count: 0 })).toBe(false);
  });
});

describe("corrections of the OTP card", () => {
  const visit = {
    id: "v1",
    visit_date: "2026-12-10",
    visit_number: 2,
    weight_kg: "7.200",
    height_length_cm: "70.50",
    muac_mm: 118,
    bilateral_pitting_oedema: null,
    wfh_value: null,
    wfh_reference_standard: null,
    weight_loss: false,
    no_weight_change: null,
    diarrhoea_days: null,
    vomiting_days: 0,
    fever_days: null,
    cough_days: null,
    temperature_c: "37.0",
    respiratory_rate_per_min: null,
    dehydrated: null,
    palmar_pallor_anaemia: null,
    superficial_infection: null,
    rutf_test: { code: "passed", label: "Passed" },
    action_medication_required: null,
    action_medication_details: null,
    rutf_sachets_dispensed: 14,
    examiner_name: null,
    visit_outcome: null,
  } as unknown as Visit;

  it("a saved visit reads back into the same request", () => {
    const body = toVisitCreate(fromVisit(visit));
    expect(body.weight_kg).toBe("7.200");
    expect(body.muac_mm).toBe(118);
    expect(body.weight_loss).toBe(false);
    expect(body.vomiting_days).toBe(0);
    expect(body.rutf_test_code).toBe("passed");
    expect(body.bilateral_pitting_oedema_code).toBeNull();
  });

  it("the admission correction has no site, date or earlier-admission link", () => {
    const admission = { admission_date: "2026-12-01", otp_registration_number: "OTP/1", muac_mm: 110, admission_criterion_muac: true, entry_category: { code: "new_admission", label: "New" } } as unknown as AdmissionAny;
    const body = admissionAsCorrection(admission) as Record<string, unknown>;
    for (const key of ["admission_date", "service_location_id", "previous_otp_admission_id", "patient_id"]) expect(key in body).toBe(false);
    expect(body.otp_registration_number).toBe("OTP/1");
    expect(body.admission_criterion_muac).toBe(true);
    expect(body.entry_category_code).toBe("new_admission");
    expect(toAdmissionCorrection({ muac_mm: "" }).muac_mm).toBeNull();
  });
});
