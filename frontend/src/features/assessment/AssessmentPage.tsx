// ASM-01: the assessment (page 1 of the card). Recorded once; corrected afterwards.
// HIV fields follow P54: their own closed section, only for a caller who may see them.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { Button, LinkButton } from "../../components/Button";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { PageHeader, Section } from "../../components/Layout";
import { useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatTimestamp } from "../../lib/dates";
import { t } from "../../text/en";
import { careStatus, useAdmission } from "../otp/OtpRecordPage";
import { refreshOtpRecord } from "../otp/refresh";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { ConflictReview, useCorrection } from "../shared/correction";
import { describeSpecValue, fromRecord, SpecView, toRequest, type FieldSpec, type FormValues } from "../shared/fields";
import { SpecForm, type SpecSection } from "../shared/SpecForm";
import { correctAssessment, getAssessment, recordAssessment, type Assessment, type AssessmentCorrection, type AssessmentCreate } from "./api";
import { HIV_SPECS, hasHivFields, HivFormSection, HivViewSection } from "./HivSection";

const a = t.assessment;

export const ASSESSMENT_SECTIONS: SpecSection[] = [
  {
    title: a.history,
    specs: [
      { name: "diarrhoea", kind: "tri", label: a.diarrhoea },
      { name: "stools_per_day_code", kind: "choice", label: a.stoolsPerDay, set: "ng_otp_stools_per_day" },
      { name: "vomiting", kind: "tri", label: a.vomiting },
      { name: "passing_urine", kind: "tri", label: a.passingUrine },
      { name: "cough", kind: "tri", label: a.cough },
      { name: "oedema_duration_as_recorded", kind: "text", label: a.oedemaDuration, maxLength: 100 },
      { name: "appetite_code", kind: "choice", label: a.appetite, set: "ng_otp_appetite" },
      { name: "breastfeeding", kind: "tri", label: a.breastfeeding },
      { name: "reported_problems", kind: "longtext", label: a.reportedProblems, maxLength: 1000, noHiv: true },
    ],
  },
  {
    title: a.examination,
    specs: [
      { name: "respiration_rate_per_min", kind: "integer", label: a.respirationRate, unit: t.visit.respiratoryRateUnit },
      { name: "respiration_rate_band_code", kind: "choice", label: a.respirationBand, set: "ng_otp_respiration_rate_band" },
      { name: "chest_indrawing", kind: "tri", label: a.chestIndrawing },
      { name: "temperature_c", kind: "decimal", places: 1, label: a.temperature, unit: t.visit.temperatureUnit },
      { name: "conjunctivae_palmar_coloration_code", kind: "choice", label: a.conjunctivae, set: "ng_otp_conjunctivae_palmar_coloration" },
      { name: "eyes_code", kind: "choice", label: a.eyes, set: "ng_otp_eyes" },
      { name: "thirsty", kind: "tri", label: a.thirsty },
      { name: "dehydration_code", kind: "choice", label: a.dehydration, set: "ng_otp_dehydration" },
      { name: "consciousness_code", kind: "choice", label: a.consciousness, set: "ng_otp_consciousness" },
      { name: "extremities_code", kind: "choice", label: a.extremities, set: "ng_otp_extremities" },
      { name: "ears_code", kind: "choice", label: a.ears, set: "ng_otp_ears" },
      { name: "mouth_code", kind: "choice", label: a.mouth, set: "ng_otp_mouth" },
      { name: "lymph_nodes_code", kind: "choice", label: a.lymphNodes, set: "ng_otp_lymph_nodes" },
      { name: "disability", kind: "tri", label: a.disability },
      { name: "skin_changes_code", kind: "choice", label: a.skinChanges, set: "ng_otp_skin_changes" },
    ],
  },
  {
    title: a.testsAndImmunisation,
    specs: [
      { name: "paracheck_code", kind: "choice", label: a.paracheck, set: "ng_otp_paracheck" },
      { name: "measles_given", kind: "tri", label: a.measles },
      { name: "fully_immunised", kind: "tri", label: a.fullyImmunised },
      { name: "on_tb_therapy", kind: "tri", label: a.onTb },
    ],
  },
];

const BASE_SPECS: FieldSpec[] = ASSESSMENT_SECTIONS.flatMap((section) => section.specs);

/** The specs for this caller: HIV fields only when they may be seen. */
export function assessmentSpecs(hivVisible: boolean): FieldSpec[] {
  return hivVisible ? [...BASE_SPECS, ...HIV_SPECS] : BASE_SPECS;
}

/** Form values -> request. HIV keys are left out entirely when they may not be seen. */
export function toAssessmentRequest(values: FormValues, hivVisible: boolean): AssessmentCreate {
  return toRequest(assessmentSpecs(hivVisible), values) as AssessmentCreate;
}

function assessmentAsRequest(record: Assessment): AssessmentCreate {
  return toAssessmentRequest(fromRecord(assessmentSpecs(record.hiv_status_visible), record as unknown as Record<string, unknown>), record.hiv_status_visible);
}

function Correct({ admissionId, record, onDone }: { admissionId: string; record: Assessment; onDone: () => void }) {
  const queryClient = useQueryClient();
  const hiv = record.hiv_status_visible;
  const specs = assessmentSpecs(hiv);
  const correction = useCorrection<Assessment, AssessmentCreate>({
    record,
    toRequest: assessmentAsRequest,
    reload: async () => {
      const latest = await getAssessment(admissionId);
      if (!latest) throw new Error("gone");
      return latest;
    },
    send: (body) => correctAssessment(admissionId, body as AssessmentCorrection),
    onSaved: async () => {
      await queryClient.invalidateQueries({ queryKey: ["otp", admissionId, "assessment"] });
      await refreshOtpRecord(queryClient, admissionId);
      onDone();
    },
  });
  const byName = Object.fromEntries(specs.map((spec) => [spec.name, spec]));
  return (
    <>
      <SpecForm
        sections={ASSESSMENT_SECTIONS}
        extraSpecs={hiv ? HIV_SPECS : []}
        initial={fromRecord(specs, record as unknown as Record<string, unknown>)}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        onSubmit={(values) => correction.submit(toAssessmentRequest(values, hiv))}
        onCancel={onDone}
        after={hiv ? (form) => <HivFormSection register={form.register} errors={form.formState.errors} values={form.watch()} /> : undefined}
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

function Create({ admissionId, hiv, onDone }: { admissionId: string; hiv: boolean; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const allowLeaveRef = useLeaveAllowed();
  const mutation = useMutation({
    mutationFn: (body: AssessmentCreate) => recordAssessment(admissionId, body),
    onSuccess: async () => {
      allowLeaveRef.current = true;
      await queryClient.invalidateQueries({ queryKey: ["otp", admissionId, "assessment"] });
      await refreshOtpRecord(queryClient, admissionId);
      onDone();
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await queryClient.invalidateQueries({ queryKey: ["otp", admissionId, "assessment"] });
    },
  });
  return (
    <SpecForm
      sections={ASSESSMENT_SECTIONS}
      extraSpecs={hiv ? HIV_SPECS : []}
      initial={Object.fromEntries(assessmentSpecs(hiv).map((spec) => [spec.name, ""]))}
      submitLabel={a.submit}
      state={saveState(mutation)}
      error={error}
      allowLeave={allowLeaveRef}
      onSubmit={(values) => {
        if (mutation.isPending) return;
        setError(null);
        mutation.mutate(toAssessmentRequest(values, hiv));
      }}
      onCancel={onDone}
      after={hiv ? (form) => <HivFormSection register={form.register} errors={form.formState.errors} values={form.watch()} /> : undefined}
    />
  );
}

export function AssessmentPage() {
  const { admissionId = "" } = useParams();
  const navigate = useNavigate();
  const access = useAccess();
  const admission = useAdmission(admissionId);
  const assessment = useQuery({ queryKey: ["otp", admissionId, "assessment"], queryFn: () => getAssessment(admissionId) });
  const [mode, setMode] = useState<"view" | "edit">("view");
  const [saved, setSaved] = useState(false);

  if (admission.isPending || assessment.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  if (assessment.isError) return <ErrorState error={assessment.error} onRetry={() => void assessment.refetch()} />;
  const record = assessment.data;
  const active = careStatus(admission.data) === "active";
  const back = <LinkButton to={`/app/otp/${admissionId}`}>{t.app.back}</LinkButton>;
  const done = () => {
    setMode("view");
    setSaved(true);
  };

  return (
    <>
      <PageHeader title={t.titles.assessment} actions={back}>
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <div className="flex flex-col gap-4">
        {saved ? <Alert tone="success" title={t.app.saved} role="status" focus /> : null}
        {record === null && mode === "view" ? (
          <Section>
            <EmptyState>{a.none}</EmptyState>
            {active && access.can("otp.assessments.create") ? (
              <Button variant="primary" className="mt-3" onClick={() => { setSaved(false); setMode("edit"); }}>
                {a.record}
              </Button>
            ) : null}
          </Section>
        ) : null}
        {record === null && mode === "edit" ? (
          <Create admissionId={admissionId} hiv={access.can("otp.hiv_status.read")} onDone={done} />
        ) : null}
        {record && mode === "edit" ? <Correct admissionId={admissionId} record={record} onDone={done} /> : null}
        {record && mode === "view" ? (
          <>
            {access.can("otp.assessments.correct") ? (
              <div>
                <Button onClick={() => { setSaved(false); setMode("edit"); }}>{t.correction.correct}</Button>
              </div>
            ) : null}
            {ASSESSMENT_SECTIONS.map((section) => (
              <Section key={section.title} title={section.title}>
                <SpecView specs={section.specs} record={record as unknown as Record<string, unknown>} />
              </Section>
            ))}
            {record.hiv_status_visible && hasHivFields(record) ? <HivViewSection record={record} /> : null}
            <p className="text-xs text-slate-600">{formatTimestamp(record.updated_at)}</p>
          </>
        ) : null}
        {mode === "view" ? (
          <div>
            <Button onClick={() => navigate(`/app/otp/${admissionId}`)}>{t.otp.backToRecord}</Button>
          </div>
        ) : null}
      </div>
    </>
  );
}
