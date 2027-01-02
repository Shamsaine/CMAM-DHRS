import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useEffect, useState, type ReactNode, type RefObject } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { Button, SaveButton } from "../../components/Button";
import { saveState, type SaveState } from "../../api/saveState";
import { refreshOtpRecord } from "../otp/refresh";
import { Dialog } from "../../components/Dialog";
import { ErrorSummary, type SummaryItem } from "../../components/ErrorSummary";
import { Alert, ErrorState, LoadingState, ServerError } from "../../components/Feedback";
import { Field } from "../../components/Field";
import { applyServerIssues, bodyPath } from "../../components/formErrors";
import { DateInput, NumberInput, SelectInput, TextArea, TextInput } from "../../components/inputs";
import { CollapsibleSection, PageHeader, SaveBar, Section } from "../../components/Layout";
import { TriStateField } from "../../components/TriState";
import { UnsavedChanges, useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate, utcToday } from "../../lib/dates";
import { displayDecimal, mmToCm, parseDecimal, subtractDecimal } from "../../lib/decimals";
import { setFlash } from "../../lib/flash";
import { choice, decimal, fromTriState, integer, muac, text, triState, type TriState } from "../../lib/forms";
import { t } from "../../text/en";
import { correctVisit, getVisit, recordVisit, type AdmissionAny, type Visit, type VisitCreate } from "../otp/api";
import { useAdmission, useVisits } from "../otp/OtpRecordPage";
import { WfhBand } from "../otp/WfhBand";
import { fullName } from "../patients/api";
import { ConflictReview, describeValue, useCorrection } from "../shared/correction";
import { decimalReading, muacReading, rules } from "../shared/formRules";
import { useReferenceSet } from "../shared/reference";

export interface VisitValues {
  visit_date: string;
  visit_number: string;
  weight_kg: string;
  height_length_cm: string;
  muac_mm: string;
  bilateral_pitting_oedema_code: string;
  wfh_value: string;
  wfh_reference_standard: string;
  weight_loss: TriState;
  no_weight_change: TriState;
  diarrhoea_days: string;
  vomiting_days: string;
  fever_days: string;
  cough_days: string;
  temperature_c: string;
  respiratory_rate_per_min: string;
  dehydrated: TriState;
  palmar_pallor_anaemia: TriState;
  superficial_infection: TriState;
  rutf_test_code: string;
  action_medication_required: TriState;
  action_medication_details: string;
  rutf_sachets_dispensed: string;
  examiner_name: string;
  visit_outcome_code: string;
}

export function emptyVisit(nextNumber: number | null): VisitValues {
  return {
    visit_date: utcToday(),
    visit_number: nextNumber ? String(nextNumber) : "",
    weight_kg: "",
    height_length_cm: "",
    muac_mm: "",
    bilateral_pitting_oedema_code: "",
    wfh_value: "",
    wfh_reference_standard: "",
    weight_loss: "",
    no_weight_change: "",
    diarrhoea_days: "",
    vomiting_days: "",
    fever_days: "",
    cough_days: "",
    temperature_c: "",
    respiratory_rate_per_min: "",
    dehydrated: "",
    palmar_pallor_anaemia: "",
    superficial_infection: "",
    rutf_test_code: "",
    action_medication_required: "",
    action_medication_details: "",
    rutf_sachets_dispensed: "",
    examiner_name: "",
    visit_outcome_code: "",
  };
}

/** Form values -> request. Blank stays null; "weight loss" and "no change" are sent only as ticked. */
export function toVisitCreate(values: VisitValues): VisitCreate {
  return {
    visit_date: values.visit_date,
    visit_number: integer(values.visit_number),
    weight_kg: decimal(values.weight_kg, 3),
    height_length_cm: decimal(values.height_length_cm, 2),
    muac_mm: muac(values.muac_mm),
    bilateral_pitting_oedema_code: choice(values.bilateral_pitting_oedema_code),
    wfh_value: decimal(values.wfh_value, 3),
    wfh_reference_standard: (choice(values.wfh_reference_standard) as VisitCreate["wfh_reference_standard"]) ?? null,
    weight_loss: triState(values.weight_loss),
    no_weight_change: triState(values.no_weight_change),
    diarrhoea_days: integer(values.diarrhoea_days),
    vomiting_days: integer(values.vomiting_days),
    fever_days: integer(values.fever_days),
    cough_days: integer(values.cough_days),
    temperature_c: decimal(values.temperature_c, 1),
    respiratory_rate_per_min: integer(values.respiratory_rate_per_min),
    dehydrated: triState(values.dehydrated),
    palmar_pallor_anaemia: triState(values.palmar_pallor_anaemia),
    superficial_infection: triState(values.superficial_infection),
    rutf_test_code: choice(values.rutf_test_code),
    action_medication_required: triState(values.action_medication_required),
    action_medication_details: text(values.action_medication_details),
    rutf_sachets_dispensed: integer(values.rutf_sachets_dispensed),
    examiner_name: text(values.examiner_name),
    visit_outcome_code: choice(values.visit_outcome_code),
  };
}

const asText = (value: string | number | null | undefined) => (value === null || value === undefined ? "" : String(value));

/** A saved visit -> form values (for a correction). */
export function fromVisit(visit: Visit): VisitValues {
  return {
    visit_date: visit.visit_date,
    visit_number: asText(visit.visit_number),
    weight_kg: asText(visit.weight_kg),
    height_length_cm: asText(visit.height_length_cm),
    muac_mm: asText(visit.muac_mm),
    bilateral_pitting_oedema_code: visit.bilateral_pitting_oedema?.code ?? "",
    wfh_value: asText(visit.wfh_value),
    wfh_reference_standard: visit.wfh_reference_standard ?? "",
    weight_loss: fromTriState(visit.weight_loss),
    no_weight_change: fromTriState(visit.no_weight_change),
    diarrhoea_days: asText(visit.diarrhoea_days),
    vomiting_days: asText(visit.vomiting_days),
    fever_days: asText(visit.fever_days),
    cough_days: asText(visit.cough_days),
    temperature_c: asText(visit.temperature_c),
    respiratory_rate_per_min: asText(visit.respiratory_rate_per_min),
    dehydrated: fromTriState(visit.dehydrated),
    palmar_pallor_anaemia: fromTriState(visit.palmar_pallor_anaemia),
    superficial_infection: fromTriState(visit.superficial_infection),
    rutf_test_code: visit.rutf_test?.code ?? "",
    action_medication_required: fromTriState(visit.action_medication_required),
    action_medication_details: visit.action_medication_details ?? "",
    rutf_sachets_dispensed: asText(visit.rutf_sachets_dispensed),
    examiner_name: visit.examiner_name ?? "",
    visit_outcome_code: visit.visit_outcome?.code ?? "",
  };
}

/** The latest recorded value of a field, from the visits or else the admission. */
function latest<T>(visits: Visit[], pick: (visit: Visit) => T | null, admission: T | null): { value: T; date: string | null } | null {
  for (let i = visits.length - 1; i >= 0; i -= 1) {
    const visit = visits[i] as Visit;
    const value = pick(visit);
    if (value !== null && value !== undefined) return { value, date: visit.visit_date };
  }
  return admission !== null && admission !== undefined ? { value: admission, date: null } : null;
}

function Previous({ children }: { children: ReactNode }) {
  return <p className="text-sm text-info-800">{children}</p>;
}

const INTEGER_FIELDS = [
  ["diarrhoea_days", t.visit.diarrhoea],
  ["vomiting_days", t.visit.vomiting],
  ["fever_days", t.visit.fever],
  ["cough_days", t.visit.cough],
] as const;

/** VIS-01 */
export function VisitNewPage() {
  const { admissionId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const admission = useAdmission(admissionId);
  const visits = useVisits(admissionId);
  const [error, setError] = useState<ApiError | null>(null);
  const [sameDate, setSameDate] = useState<{ visit: Visit; values: VisitValues } | null>(null);
  const leaveAllowedRef = useLeaveAllowed();

  const mutation = useMutation({
    mutationFn: (body: VisitCreate) => recordVisit(admissionId, body),
    onSuccess: async (visit) => {
      leaveAllowedRef.current = true;
      setFlash({ kind: "visit_saved", admissionId, outcomeCode: visit.visit_outcome?.code ?? null });
      await refreshOtpRecord(queryClient, admissionId);
      navigate(`/app/otp/${admissionId}`);
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      // The result of a POST that lost its connection is unknown: reload and let the user check.
      if (apiError.unconfirmed) await queryClient.invalidateQueries({ queryKey: ["otp", admissionId] });
    },
  });

  function send(formValues: VisitValues) {
    if (mutation.isPending) return;
    setError(null);
    setSameDate(null);
    mutation.mutate(toVisitCreate(formValues));
  }

  if (admission.isPending || visits.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  if (visits.isError) return <ErrorState error={visits.error} onRetry={() => void visits.refetch()} />;
  const list = visits.data;
  const lastNumber = list.reduce<number | null>((max, visit) => (visit.visit_number && (!max || visit.visit_number > max) ? visit.visit_number : max), null);

  return (
    <>
      <PageHeader title={t.visit.heading}>
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <VisitForm
        record={admission.data}
        earlier={list}
        initial={emptyVisit(lastNumber ? lastNumber + 1 : null)}
        state={saveState(mutation)}
        error={error}
        submitLabel={t.visit.submit}
        allowLeave={leaveAllowedRef}
        onCancel={() => navigate(`/app/otp/${admissionId}`)}
        onSubmit={(formValues) => {
          if (mutation.isPending) return;
          const existing = list.find((visit) => visit.visit_date === formValues.visit_date);
          if (existing) {
            setSameDate({ visit: existing, values: formValues });
            return;
          }
          send(formValues);
        }}
      />

      <Dialog open={sameDate !== null} title={t.visit.sameDateHeading} onClose={() => setSameDate(null)}>
        <p>{t.visit.sameDateBody}</p>
        {sameDate ? (
          <div className="rounded-lg border border-slate-300 p-3">
            <p className="font-semibold">
              {formatDate(sameDate.visit.visit_date)}
              {sameDate.visit.visit_number ? ` · ${t.otp.visitNumber} ${sameDate.visit.visit_number}` : ""}
            </p>
            <p>
              {[sameDate.visit.weight_kg ? `${displayDecimal(sameDate.visit.weight_kg)} kg` : null, sameDate.visit.muac_mm !== null ? `${sameDate.visit.muac_mm} mm` : null, sameDate.visit.visit_outcome?.label ?? null]
                .filter(Boolean)
                .join(" · ") || t.app.notRecorded}
            </p>
            <Link to={`/app/otp/${admissionId}/visits/${sameDate.visit.id}`} className="text-brand-800 underline" target="_blank" rel="noopener">
              {t.titles.visit}
            </Link>
          </div>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" disabled={mutation.isPending} onClick={() => sameDate && send(sameDate.values)}>
            {t.visit.sameDateConfirm}
          </Button>
          <Button onClick={() => setSameDate(null)}>{t.app.cancel}</Button>
        </div>
      </Dialog>
    </>
  );
}

/** VIS-03: correct a visit. Only the changed fields are sent, with the visit's exact version. */
export function VisitCorrectPage() {
  const { admissionId = "", visitId = "" } = useParams();
  const admission = useAdmission(admissionId);
  const visits = useVisits(admissionId);
  const visit = useQuery({ queryKey: ["otp", admissionId, "visit", visitId], queryFn: () => getVisit(visitId) });
  if (admission.isPending || visits.isPending || visit.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  if (visits.isError) return <ErrorState error={visits.error} onRetry={() => void visits.refetch()} />;
  if (visit.isError) return <ErrorState error={visit.error} onRetry={() => void visit.refetch()} />;
  return <CorrectVisit admissionId={admissionId} record={admission.data} visits={visits.data} visit={visit.data} />;
}

const VISIT_LABELS: Record<keyof VisitValues, string> = {
  visit_date: t.visit.date,
  visit_number: t.visit.number,
  weight_kg: t.admission.weight,
  height_length_cm: t.admission.height,
  muac_mm: t.admission.muac,
  bilateral_pitting_oedema_code: t.admission.oedema,
  wfh_value: t.admission.wfh,
  wfh_reference_standard: t.admission.wfhStandard,
  weight_loss: t.visit.weightLoss,
  no_weight_change: t.visit.noWeightChange,
  diarrhoea_days: t.visit.diarrhoea,
  vomiting_days: t.visit.vomiting,
  fever_days: t.visit.fever,
  cough_days: t.visit.cough,
  temperature_c: t.visit.temperature,
  respiratory_rate_per_min: t.visit.respiratoryRate,
  dehydrated: t.visit.dehydrated,
  palmar_pallor_anaemia: t.visit.pallor,
  superficial_infection: t.visit.infection,
  rutf_test_code: t.visit.rutfTest,
  action_medication_required: t.visit.medicationRequired,
  action_medication_details: t.visit.medicationDetails,
  rutf_sachets_dispensed: t.visit.sachets,
  examiner_name: t.visit.examiner,
  visit_outcome_code: t.visit.outcome,
};

function CorrectVisit({ admissionId, record, visits, visit }: { admissionId: string; record: AdmissionAny; visits: Visit[]; visit: Visit }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const leaveAllowedRef = useLeaveAllowed();
  const oedema = useReferenceSet("ng_otp_oedema_grade");
  const rutf = useReferenceSet("ng_otp_rutf_test");
  const outcomes = useReferenceSet("ng_otp_visit_outcome");
  const correction = useCorrection<Visit, VisitCreate>({
    record: visit,
    toRequest: (saved) => toVisitCreate(fromVisit(saved)),
    reload: () => getVisit(visit.id),
    send: (body) => correctVisit(visit.id, body),
    onSaved: async () => {
      leaveAllowedRef.current = true;
      await refreshOtpRecord(queryClient, admissionId);
      await queryClient.invalidateQueries({ queryKey: ["otp", admissionId, "visit", visit.id] });
      navigate(`/app/otp/${admissionId}/visits/${visit.id}`);
    },
  });
  // "Previous" values come from the visits before this one.
  const earlier = visits.filter((item) => item.id !== visit.id && item.visit_date <= visit.visit_date);
  const choiceLabels: Record<string, string> = Object.fromEntries(
    [...(oedema.data ?? []), ...(rutf.data ?? []), ...(outcomes.data ?? [])].map((item) => [item.code, item.label]),
  );
  return (
    <>
      <PageHeader title={t.titles.visitCorrect} actions={<Link to={`/app/otp/${admissionId}/visits/${visit.id}`} className="text-brand-800 underline">{t.app.back}</Link>}>
        <p className="text-lg text-slate-800">{fullName(record.patient)}</p>
        <p className="text-slate-700">{formatDate(visit.visit_date)}</p>
      </PageHeader>
      <VisitForm
        record={record}
        earlier={earlier}
        initial={fromVisit(correction.base)}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        submitLabel={t.correction.save}
        allowLeave={leaveAllowedRef}
        onCancel={() => navigate(`/app/otp/${admissionId}/visits/${visit.id}`)}
        onSubmit={(values) => correction.submit(toVisitCreate(values))}
      />
      <ConflictReview<Visit, VisitCreate>
        conflict={correction.conflict}
        label={(key) => VISIT_LABELS[key as keyof VisitValues] ?? String(key)}
        describe={(key, value) =>
          key === "wfh_reference_standard" && typeof value === "string"
            ? (t.admission.wfhStandards[value as keyof typeof t.admission.wfhStandards] ?? value)
            : describeValue(value, choiceLabels)
        }
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}

/** The visit form, for a new visit and a correction alike. */
function VisitForm({
  record,
  earlier,
  initial,
  state,
  error,
  nothingChanged = false,
  submitLabel,
  allowLeave,
  onCancel,
  onSubmit,
}: {
  record: AdmissionAny;
  earlier: Visit[];
  initial: VisitValues;
  state: SaveState;
  error: ApiError | null;
  nothingChanged?: boolean;
  submitLabel: string;
  allowLeave: RefObject<boolean>;
  onCancel: () => void;
  onSubmit: (values: VisitValues) => void;
}) {
  const oedema = useReferenceSet("ng_otp_oedema_grade");
  const rutf = useReferenceSet("ng_otp_rutf_test");
  const outcomes = useReferenceSet("ng_otp_visit_outcome");
  const form = useForm<VisitValues>({ values: initial, resetOptions: { keepDirtyValues: true }, mode: "onBlur" });
  const { register, handleSubmit, watch, setFocus, setError: setFieldError, formState } = form;
  const values = watch();
  const list = earlier;

  useEffect(() => {
    if (error?.kind === "invalid") applyServerIssues(error, setFieldError, bodyPath<VisitValues>);
  }, [error, setFieldError]);

  const submit = handleSubmit((formValues) => {
    if (state === "saving") return;
    onSubmit(formValues);
  });

  const previousWeight = latest(list, (visit) => visit.weight_kg, record.weight_kg);
  const previousHeight = latest(list, (visit) => visit.height_length_cm, record.height_length_cm);
  const previousMuac = latest(list, (visit) => visit.muac_mm, record.muac_mm);
  const previousOedema = latest(list, (visit) => visit.bilateral_pitting_oedema?.label ?? null, record.bilateral_pitting_oedema?.label ?? null);
  const typedWeight = parseDecimal(values.weight_kg, 3);
  const change = typedWeight?.ok && previousWeight ? subtractDecimal(typedWeight.value, previousWeight.value) : null;
  const when = (date: string | null) => (date ? formatDate(date) : t.otp.admitted.toLowerCase());

  const errors = formState.errors;
  const labels: Partial<Record<keyof VisitValues, string>> = {
    visit_date: t.visit.date,
    visit_number: t.visit.number,
    weight_kg: t.admission.weight,
    height_length_cm: t.admission.height,
    muac_mm: t.admission.muac,
    wfh_value: t.admission.wfh,
    diarrhoea_days: t.visit.diarrhoea,
    vomiting_days: t.visit.vomiting,
    fever_days: t.visit.fever,
    cough_days: t.visit.cough,
    temperature_c: t.visit.temperature,
    respiratory_rate_per_min: t.visit.respiratoryRate,
    rutf_sachets_dispensed: t.visit.sachets,
  };
  // The sections of the card, with the fields each holds (for "n of m filled in" and errors).
  const sectionFields = {
    measurements: ["weight_kg", "height_length_cm", "muac_mm", "bilateral_pitting_oedema_code", "wfh_value", "wfh_reference_standard", "weight_loss", "no_weight_change"],
    symptoms: INTEGER_FIELDS.map(([name]) => name),
    examination: ["temperature_c", "respiratory_rate_per_min", "dehydrated", "palmar_pallor_anaemia", "superficial_infection"],
    action: ["rutf_test_code", "action_medication_required", "action_medication_details", "rutf_sachets_dispensed", "examiner_name", "visit_outcome_code"],
  } satisfies Record<string, (keyof VisitValues)[]>;
  const sectionState = (fields: readonly (keyof VisitValues)[]) => ({
    filled: fields.filter((name) => {
      const value = values[name];
      return value !== "" && value !== null && value !== undefined;
    }).length,
    total: fields.length,
    hasError: fields.some((name) => Boolean(errors[name])),
  });

  const summary: SummaryItem[] = (Object.keys(labels) as (keyof VisitValues)[])
    .filter((name) => errors[name]?.message)
    .map((name) => ({ name, message: `${labels[name]}: ${errors[name]?.message}` }));

  return (
    <>
      <UnsavedChanges when={formState.isDirty} allowed={allowLeave} />
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <ErrorSummary items={summary} onSelect={(name) => setFocus(name as keyof VisitValues)} />
        {error ? <ServerError error={error} /> : null}
        {nothingChanged ? <Alert tone="info" title={t.correction.nothingChanged} role="status" focus /> : null}
        <Section>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label={t.visit.date} error={errors.visit_date?.message}>
              {({ id, describedBy, invalid }) => (
                <DateInput id={id} max={utcToday()} describedBy={describedBy} invalid={invalid} {...register("visit_date", { validate: rules.pastDate(true) })} />
              )}
            </Field>
            <Field label={t.visit.number} optional error={errors.visit_number?.message}>
              {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("visit_number", { validate: rules.integer })} />}
            </Field>
          </div>
        </Section>

        <CollapsibleSection title={t.visit.measurements} startOpen {...sectionState(sectionFields.measurements)}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="flex flex-col gap-1">
              <Field label={t.admission.weight} unit="kg" optional error={errors.weight_kg?.message} reading={decimalReading(values.weight_kg, 3)}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("weight_kg", { validate: rules.decimal(3) })} />}
              </Field>
              <Previous>
                {previousWeight ? `${t.visit.previous}: ${displayDecimal(previousWeight.value)} kg (${when(previousWeight.date)})` : t.visit.noPrevious}
              </Previous>
              {change !== null ? (
                <p className="text-sm font-semibold" aria-live="polite">
                  {t.visit.change}: {change} {t.visit.changeUnit}
                </p>
              ) : null}
            </div>
            <div className="flex flex-col gap-1">
              <Field label={t.admission.height} unit="cm" optional error={errors.height_length_cm?.message} reading={decimalReading(values.height_length_cm, 2)}>
                {({ id, describedBy, invalid }) => (
                  <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("height_length_cm", { validate: rules.decimal(2) })} />
                )}
              </Field>
              {previousHeight ? <Previous>{`${t.visit.previous}: ${displayDecimal(previousHeight.value)} cm (${when(previousHeight.date)})`}</Previous> : null}
            </div>
            <div className="flex flex-col gap-1">
              <Field label={t.admission.muac} unit="mm" optional error={errors.muac_mm?.message} reading={muacReading(values.muac_mm)}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("muac_mm", { validate: rules.muac })} />}
              </Field>
              {previousMuac ? <Previous>{`${t.visit.previous}: ${previousMuac.value} mm = ${mmToCm(previousMuac.value)} cm (${when(previousMuac.date)})`}</Previous> : null}
            </div>
            <div className="flex flex-col gap-1">
              <Field label={t.admission.oedema} optional>
                {({ id }) => <SelectInput id={id} choices={oedema.data ?? []} {...register("bilateral_pitting_oedema_code")} />}
              </Field>
              {previousOedema ? <Previous>{`${t.visit.previous}: ${previousOedema.value} (${when(previousOedema.date)})`}</Previous> : null}
            </div>
            <div className="md:col-span-2">
              <WfhBand
                sexCode={record.patient.sex?.code}
                height={values.height_length_cm}
                weight={values.weight_kg}
              />
            </div>
            <Field label={t.admission.wfh} optional error={errors.wfh_value?.message} reading={decimalReading(values.wfh_value, 3)}>
              {({ id, describedBy, invalid }) => <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("wfh_value", { validate: rules.decimal(3) })} />}
            </Field>
            <Field label={t.admission.wfhStandard} optional>
              {({ id }) => (
                <SelectInput
                  id={id}
                  choices={[
                    { code: "who_z_score", label: t.admission.wfhStandards.who_z_score as string },
                    { code: "nchs_percent_median", label: t.admission.wfhStandards.nchs_percent_median as string },
                  ]}
                  {...register("wfh_reference_standard")}
                />
              )}
            </Field>
          </div>
          <div className="mt-4 flex flex-col gap-3">
            <p className="text-sm text-slate-700">{t.visit.ticksHelp}</p>
            <TriStateField label={t.visit.weightLoss} registration={register("weight_loss")} />
            <TriStateField label={t.visit.noWeightChange} registration={register("no_weight_change")} />
          </div>
        </CollapsibleSection>

        <CollapsibleSection title={t.visit.symptoms} {...sectionState(sectionFields.symptoms)}>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            {INTEGER_FIELDS.map(([name, label]) => (
              <Field key={name} label={label} unit={t.visit.days} optional error={errors[name]?.message}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register(name, { validate: rules.integer })} />}
              </Field>
            ))}
          </div>
        </CollapsibleSection>

        <CollapsibleSection title={t.visit.examination} {...sectionState(sectionFields.examination)}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label={t.visit.temperature} unit={t.visit.temperatureUnit} optional error={errors.temperature_c?.message} reading={decimalReading(values.temperature_c, 1)}>
              {({ id, describedBy, invalid }) => <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("temperature_c", { validate: rules.decimal(1) })} />}
            </Field>
            <Field label={t.visit.respiratoryRate} unit={t.visit.respiratoryRateUnit} optional error={errors.respiratory_rate_per_min?.message}>
              {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("respiratory_rate_per_min", { validate: rules.integer })} />}
            </Field>
          </div>
          <div className="mt-4 flex flex-col gap-3">
            <TriStateField label={t.visit.dehydrated} registration={register("dehydrated")} />
            <TriStateField label={t.visit.pallor} registration={register("palmar_pallor_anaemia")} />
            <TriStateField label={t.visit.infection} registration={register("superficial_infection")} />
          </div>
        </CollapsibleSection>

        <CollapsibleSection title={t.visit.action} startOpen {...sectionState(sectionFields.action)}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label={t.visit.rutfTest} optional>
              {({ id }) => <SelectInput id={id} choices={rutf.data ?? []} {...register("rutf_test_code")} />}
            </Field>
            <div />
            <div className="md:col-span-2">
              <TriStateField label={t.visit.medicationRequired} registration={register("action_medication_required")} />
            </div>
            <div className="md:col-span-2">
              <Field label={t.visit.medicationDetails} optional noHiv>
                {({ id, describedBy }) => <TextArea id={id} describedBy={describedBy} maxLength={500} {...register("action_medication_details")} />}
              </Field>
            </div>
            <Field label={t.visit.sachets} unit={t.visit.sachetsUnit} optional error={errors.rutf_sachets_dispensed?.message}>
              {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("rutf_sachets_dispensed", { validate: rules.integer })} />}
            </Field>
            <Field label={t.visit.examiner} optional>
              {({ id }) => <TextInput id={id} maxLength={200} autoComplete="off" {...register("examiner_name")} />}
            </Field>
            <div className="md:col-span-2">
              <Field label={t.visit.outcome} optional hint={t.visit.outcomeHelp}>
                {({ id, describedBy }) => <SelectInput id={id} describedBy={describedBy} choices={outcomes.data ?? []} {...register("visit_outcome_code")} />}
              </Field>
            </div>
          </div>
        </CollapsibleSection>

        <SaveBar>
          <SaveButton state={state} label={submitLabel} />
          <Button onClick={onCancel}>{t.app.cancel}</Button>
        </SaveBar>
      </form>
    </>
  );
}
