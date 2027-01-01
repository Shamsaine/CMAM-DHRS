// ADM-02: correct an OTP admission. The site and date are not part of a correction; the earlier
// admission link is not offered here. Only changed fields are sent, with the exact version.
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import { LinkButton } from "../../components/Button";
import { ErrorState, LoadingState } from "../../components/Feedback";
import { PageHeader } from "../../components/Layout";
import { useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate } from "../../lib/dates";
import { t } from "../../text/en";
import { fullName } from "../patients/api";
import { ConflictReview, useCorrection } from "../shared/correction";
import { describeSpecValue, fromRecord, toRequest, type FieldSpec, type FormValues } from "../shared/fields";
import { SpecForm, type SpecSection } from "../shared/SpecForm";
import { correctAdmission, getAdmission, type AdmissionAny, type AdmissionCorrection } from "./api";
import { useAdmission } from "./OtpRecordPage";
import { refreshOtpRecord } from "./refresh";

const ad = t.admission;

export const ADMISSION_CORRECTION_SECTIONS: SpecSection[] = [
  {
    title: ad.sectionAdmission,
    specs: [
      { name: "otp_registration_number", kind: "text", label: ad.registrationNumber, maxLength: 100 },
      { name: "age_months", kind: "integer", label: ad.ageMonths, unit: ad.ageUnit },
      { name: "referral_source_code", kind: "choice", label: ad.referralSource, set: "ng_otp_referral_source" },
      { name: "distance_to_home_hours", kind: "decimal", places: 2, label: ad.distance, unit: ad.distanceUnit },
      { name: "community_health_worker_name", kind: "text", label: ad.chw, maxLength: 200 },
      { name: "entry_category_code", kind: "choice", label: ad.entryCategory, set: "ng_otp_entry_category" },
      { name: "entry_subtype_code", kind: "choice", label: ad.entrySubtype, set: "ng_otp_entry_subtype" },
    ],
  },
  {
    title: ad.cardTicks,
    specs: [
      { name: "card_readmission", kind: "tri", label: ad.cardReadmission },
      { name: "card_relapse", kind: "tri", label: ad.cardRelapse },
      { name: "card_defaulter", kind: "tri", label: ad.cardDefaulter },
    ],
  },
  {
    title: ad.sectionMeasurements,
    specs: [
      { name: "weight_kg", kind: "decimal", places: 3, label: ad.weight, unit: "kg" },
      { name: "height_length_cm", kind: "decimal", places: 2, label: ad.height, unit: "cm" },
      { name: "muac_mm", kind: "muac", label: ad.muac },
      { name: "bilateral_pitting_oedema_code", kind: "choice", label: ad.oedema, set: "ng_otp_oedema_grade" },
      { name: "wfh_value", kind: "decimal", places: 3, label: ad.wfh },
      { name: "wfh_reference_standard", kind: "wfhStandard", label: ad.wfhStandard },
    ],
  },
  {
    title: ad.criteria,
    specs: [
      { name: "admission_criterion_oedema", kind: "tri", label: ad.criterionOedema },
      { name: "admission_criterion_muac", kind: "tri", label: ad.criterionMuac },
      { name: "admission_criterion_wfh", kind: "tri", label: ad.criterionWfh },
    ],
  },
];

const SPECS: FieldSpec[] = ADMISSION_CORRECTION_SECTIONS.flatMap((section) => section.specs);
type CorrectionValues = Omit<AdmissionCorrection, "expected_updated_at">;

export function toAdmissionCorrection(values: FormValues): CorrectionValues {
  return toRequest(SPECS, values) as CorrectionValues;
}

export function admissionAsCorrection(record: AdmissionAny): CorrectionValues {
  return toAdmissionCorrection(fromRecord(SPECS, record as unknown as Record<string, unknown>));
}

export function AdmissionCorrectPage() {
  const { admissionId = "" } = useParams();
  const admission = useAdmission(admissionId);
  if (admission.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  return <CorrectAdmission admissionId={admissionId} record={admission.data} />;
}

function CorrectAdmission({ admissionId, record }: { admissionId: string; record: AdmissionAny }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const allowLeaveRef = useLeaveAllowed();
  const correction = useCorrection<AdmissionAny, CorrectionValues>({
    record,
    toRequest: admissionAsCorrection,
    reload: () => getAdmission(admissionId),
    send: (body) => correctAdmission(admissionId, body as AdmissionCorrection),
    onSaved: async () => {
      allowLeaveRef.current = true;
      await refreshOtpRecord(queryClient, admissionId);
      navigate(`/app/otp/${admissionId}`);
    },
  });
  const byName = Object.fromEntries(SPECS.map((spec) => [spec.name, spec]));
  return (
    <>
      <PageHeader title={t.titles.admissionCorrect} actions={<LinkButton to={`/app/otp/${admissionId}`}>{t.otp.backToRecord}</LinkButton>}>
        <p className="text-lg text-slate-800">{fullName(record.patient)}</p>
        <p className="text-slate-700">
          {t.otp.admitted} {formatDate(record.admission_date)}
        </p>
      </PageHeader>
      <SpecForm
        sections={ADMISSION_CORRECTION_SECTIONS}
        initial={fromRecord(SPECS, correction.base as unknown as Record<string, unknown>)}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        allowLeave={allowLeaveRef}
        onSubmit={(values) => correction.submit(toAdmissionCorrection(values))}
        onCancel={() => navigate(`/app/otp/${admissionId}`)}
      />
      <ConflictReview
        conflict={correction.conflict}
        label={(key) => byName[key as string]?.label ?? String(key)}
        describe={(key, value) => describeSpecValue(byName[key as string], value)}
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}
