// MED-01 list, MED-02 record, MED-03 one medicine with its correction. No dose advice: the dose is
// written as on the card.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState, type SaveState } from "../../api/saveState";
import { Button, LinkButton, SaveButton } from "../../components/Button";
import { ErrorSummary } from "../../components/ErrorSummary";
import { Alert, EmptyState, ErrorState, LoadingState, ServerError } from "../../components/Feedback";
import { Field } from "../../components/Field";
import { DateInput, SelectInput, TextInput } from "../../components/inputs";
import { DataList, PageHeader, SaveBar, Section } from "../../components/Layout";
import { UnsavedChanges, useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate, formatTimestamp, utcToday } from "../../lib/dates";
import { choice, text } from "../../lib/forms";
import { t } from "../../text/en";
import { careStatus, useAdmission, useVisits } from "../otp/OtpRecordPage";
import { refreshOtpRecord } from "../otp/refresh";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { ConflictReview, describeValue, useCorrection } from "../shared/correction";
import { rules } from "../shared/formRules";
import { useReferenceSet } from "../shared/reference";
import { correctTreatment, getTreatment, listAllTreatments, recordTreatment, type Treatment, type TreatmentCreate, type TreatmentDetail } from "./api";
import { isHivMedication, OTHER_MEDICATION } from "./hiv";

const m = t.medicines;

export interface TreatmentValues {
  medication_code: string;
  given_on: string;
  timing_code: string;
  dosage_as_recorded: string;
  drug_name: string;
  otp_follow_up_visit_id: string;
}

export function emptyTreatment(): TreatmentValues {
  return { medication_code: "", given_on: utcToday(), timing_code: "", dosage_as_recorded: "", drug_name: "", otp_follow_up_visit_id: "" };
}

/** Form values -> request. The drug name is sent only with the "other" medicine. */
export function toTreatmentRequest(values: TreatmentValues): TreatmentCreate {
  return {
    medication_code: values.medication_code,
    given_on: values.given_on,
    timing_code: choice(values.timing_code),
    dosage_as_recorded: text(values.dosage_as_recorded),
    drug_name: values.medication_code === OTHER_MEDICATION ? text(values.drug_name) : null,
    otp_follow_up_visit_id: choice(values.otp_follow_up_visit_id),
  };
}

export function fromTreatment(record: Treatment): TreatmentValues {
  return {
    medication_code: record.medication.code,
    given_on: record.given_on,
    timing_code: record.timing?.code ?? "",
    dosage_as_recorded: record.dosage_as_recorded ?? "",
    drug_name: record.drug_name ?? "",
    otp_follow_up_visit_id: record.otp_follow_up_visit_id ?? "",
  };
}

const labels: Record<keyof TreatmentValues, string> = {
  medication_code: m.medication,
  given_on: m.givenOn,
  timing_code: m.timing,
  dosage_as_recorded: m.dosage,
  drug_name: m.drugName,
  otp_follow_up_visit_id: m.visit,
};

function TreatmentForm({
  admissionId,
  initial,
  hivVisible,
  submitLabel,
  state,
  error,
  nothingChanged,
  onSubmit,
  onCancel,
  allowLeave,
}: {
  admissionId: string;
  initial: TreatmentValues;
  hivVisible: boolean;
  submitLabel: string;
  state: SaveState;
  error: ApiError | null;
  nothingChanged?: boolean;
  onSubmit: (values: TreatmentValues) => void;
  onCancel: () => void;
  allowLeave?: ReturnType<typeof useLeaveAllowed>;
}) {
  const medications = useReferenceSet("ng_otp_treatment_medication");
  const timings = useReferenceSet("ng_otp_treatment_timing");
  const visits = useVisits(admissionId);
  const form = useForm<TreatmentValues>({ defaultValues: initial, mode: "onBlur" });
  const { register, handleSubmit, watch, setFocus, formState } = form;
  const medication = watch("medication_code");
  const errors = formState.errors;
  const choices = (medications.data ?? []).filter((item) => hivVisible || !isHivMedication(item.code));
  const summary = (Object.keys(labels) as (keyof TreatmentValues)[])
    .filter((name) => errors[name]?.message)
    .map((name) => ({ name, message: `${labels[name]}: ${errors[name]?.message}` }));
  return (
    <>
      <UnsavedChanges when={formState.isDirty} allowed={allowLeave} />
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={handleSubmit((values) => {
          if (state === "saving") return;
          onSubmit(values);
        })}
      >
        <ErrorSummary items={summary} onSelect={(name) => setFocus(name as keyof TreatmentValues)} />
        {error ? <ServerError error={error} /> : null}
        {nothingChanged ? <Alert tone="info" title={t.correction.nothingChanged} role="status" focus /> : null}
        <Section>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label={m.medication} error={errors.medication_code?.message}>
              {({ id, describedBy, invalid }) => (
                <SelectInput id={id} describedBy={describedBy} invalid={invalid} choices={choices} blankLabel={t.app.choose} {...register("medication_code", { required: t.errors.field.chooseOne })} />
              )}
            </Field>
            <Field label={m.givenOn} error={errors.given_on?.message}>
              {({ id, describedBy, invalid }) => <DateInput id={id} max={utcToday()} describedBy={describedBy} invalid={invalid} {...register("given_on", { validate: rules.pastDate(true) })} />}
            </Field>
            {medication === OTHER_MEDICATION ? (
              <Field label={m.drugName} error={errors.drug_name?.message} noHiv>
                {({ id, describedBy, invalid }) => (
                  <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={200} {...register("drug_name", { validate: (value) => Boolean(value.trim()) || t.errors.field.required })} />
                )}
              </Field>
            ) : null}
            <Field label={m.timing} optional>
              {({ id }) => <SelectInput id={id} choices={timings.data ?? []} {...register("timing_code")} />}
            </Field>
            <Field label={m.dosage} optional hint={m.dosageHint}>
              {({ id, describedBy }) => <TextInput id={id} describedBy={describedBy} maxLength={200} autoComplete="off" {...register("dosage_as_recorded")} />}
            </Field>
            <Field label={m.visit} optional>
              {({ id }) => (
                <SelectInput
                  id={id}
                  blankLabel={m.noVisit}
                  choices={[...(visits.data ?? [])].reverse().map((visit) => ({ code: visit.id, label: `${formatDate(visit.visit_date)}${visit.visit_number ? ` · ${t.otp.visitNumber} ${visit.visit_number}` : ""}` }))}
                  {...register("otp_follow_up_visit_id")}
                />
              )}
            </Field>
          </div>
        </Section>
        <SaveBar>
          <SaveButton state={state} label={submitLabel} />
          <Button onClick={onCancel}>{t.app.cancel}</Button>
        </SaveBar>
      </form>
    </>
  );
}

function useTreatments(admissionId: string) {
  return useQuery({ queryKey: ["otp", admissionId, "treatments"], queryFn: () => listAllTreatments(admissionId) });
}

function TreatmentRows({ admissionId, items }: { admissionId: string; items: Treatment[] }) {
  if (items.length === 0) return <EmptyState>{m.none}</EmptyState>;
  return (
    <ul className="flex flex-col divide-y divide-slate-200">
      {[...items].reverse().map((item) => (
        <li key={item.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
          <Link to={`/app/otp/${admissionId}/treatments/${item.id}`} className="font-semibold text-brand-800 underline">
            {item.medication.label}
            {item.drug_name ? ` – ${item.drug_name}` : ""}
          </Link>
          <span className="text-slate-800">{[formatDate(item.given_on), item.timing?.label, item.dosage_as_recorded].filter(Boolean).join(" · ")}</span>
        </li>
      ))}
    </ul>
  );
}

/** MED-01 */
export function TreatmentsPage() {
  const { admissionId = "" } = useParams();
  const access = useAccess();
  const admission = useAdmission(admissionId);
  const treatments = useTreatments(admissionId);
  if (admission.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  const active = careStatus(admission.data) === "active";
  const general = (treatments.data?.items ?? []).filter((item) => !isHivMedication(item.medication.code));
  const hiv = (treatments.data?.items ?? []).filter((item) => isHivMedication(item.medication.code));
  return (
    <>
      <PageHeader
        title={t.titles.medicines}
        actions={
          <>
            {active && access.can("otp.treatments.create") ? (
              <LinkButton to={`/app/otp/${admissionId}/treatments/new`} variant="primary">
                {t.otp.recordMedicine}
              </LinkButton>
            ) : null}
            <LinkButton to={`/app/otp/${admissionId}`}>{t.otp.backToRecord}</LinkButton>
          </>
        }
      >
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <div className="flex flex-col gap-4">
        <Section title={m.routine}>
          {treatments.isPending ? <LoadingState /> : null}
          {treatments.isError ? <ErrorState error={treatments.error} onRetry={() => void treatments.refetch()} /> : null}
          {treatments.data ? <TreatmentRows admissionId={admissionId} items={general} /> : null}
        </Section>
        {treatments.data?.hivVisible ? (
          <details className="rounded-xl border border-slate-300 bg-white p-4">
            <summary className="min-h-11 cursor-pointer py-2 text-lg font-bold">{m.hivSection}</summary>
            <TreatmentRows admissionId={admissionId} items={hiv} />
          </details>
        ) : null}
      </div>
    </>
  );
}

/** MED-02 */
export function TreatmentNewPage() {
  const { admissionId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const admission = useAdmission(admissionId);
  const treatments = useTreatments(admissionId);
  const allowLeaveRef = useLeaveAllowed();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (body: TreatmentCreate) => recordTreatment(admissionId, body),
    onSuccess: async () => {
      allowLeaveRef.current = true;
      await refreshOtpRecord(queryClient, admissionId);
      navigate(`/app/otp/${admissionId}/treatments`);
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await queryClient.invalidateQueries({ queryKey: ["otp", admissionId, "treatments"] });
    },
  });
  if (admission.isPending || treatments.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  return (
    <>
      <PageHeader title={m.newHeading}>
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <TreatmentForm
        admissionId={admissionId}
        initial={emptyTreatment()}
        hivVisible={treatments.data?.hivVisible ?? false}
        submitLabel={m.submit}
        state={saveState(mutation)}
        error={error}
        allowLeave={allowLeaveRef}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(toTreatmentRequest(values));
        }}
        onCancel={() => navigate(`/app/otp/${admissionId}/treatments`)}
      />
    </>
  );
}

function CorrectTreatment({ record, hivVisible, onDone }: { record: TreatmentDetail; hivVisible: boolean; onDone: () => void }) {
  const queryClient = useQueryClient();
  const medications = useReferenceSet("ng_otp_treatment_medication");
  const timings = useReferenceSet("ng_otp_treatment_timing");
  const correction = useCorrection<TreatmentDetail, TreatmentCreate>({
    record,
    toRequest: (latest) => toTreatmentRequest(fromTreatment(latest)),
    reload: () => getTreatment(record.id),
    send: (body) => correctTreatment(record.id, body),
    onSaved: async (saved) => {
      queryClient.setQueryData(["otp", record.otp_admission_id, "treatment", record.id], saved);
      await refreshOtpRecord(queryClient, record.otp_admission_id);
      onDone();
    },
  });
  const names = Object.fromEntries([...(medications.data ?? []), ...(timings.data ?? [])].map((item) => [item.code, item.label]));
  return (
    <>
      <TreatmentForm
        admissionId={record.otp_admission_id}
        initial={fromTreatment(record)}
        hivVisible={hivVisible}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        onSubmit={(values) => correction.submit(toTreatmentRequest(values))}
        onCancel={onDone}
      />
      <ConflictReview
        conflict={correction.conflict}
        label={(key) => labels[key as keyof TreatmentValues] ?? String(key)}
        describe={(_key, value) => describeValue(value, names)}
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}

/** MED-03 */
export function TreatmentPage() {
  const { admissionId = "", treatmentId = "" } = useParams();
  const access = useAccess();
  const query = useQuery({ queryKey: ["otp", admissionId, "treatment", treatmentId], queryFn: () => getTreatment(treatmentId) });
  const treatments = useTreatments(admissionId);
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const record = query.data;
  return (
    <>
      <PageHeader title={t.titles.medicine} actions={<LinkButton to={`/app/otp/${admissionId}/treatments`}>{t.app.back}</LinkButton>}>
        <p className="text-lg text-slate-800">{fullName(record.admission.patient)}</p>
      </PageHeader>
      {saved ? (
        <div className="mb-4">
          <Alert tone="success" title={t.app.saved} role="status" focus />
        </div>
      ) : null}
      {editing ? (
        <CorrectTreatment
          record={record}
          hivVisible={treatments.data?.hivVisible ?? false}
          onDone={() => {
            setEditing(false);
            setSaved(true);
          }}
        />
      ) : (
        <Section
          actions={
            access.can("otp.treatments.correct") ? (
              <Button
                onClick={() => {
                  setSaved(false);
                  setEditing(true);
                }}
              >
                {t.correction.correct}
              </Button>
            ) : null
          }
        >
          <DataList
            items={[
              { term: m.medication, value: record.medication.label },
              { term: m.drugName, value: record.drug_name ?? "" },
              { term: m.givenOn, value: formatDate(record.given_on) },
              { term: m.timing, value: record.timing?.label ?? "" },
              { term: m.dosage, value: record.dosage_as_recorded ?? "" },
            ].filter((item) => item.term !== m.drugName || record.medication.code === OTHER_MEDICATION)}
          />
          <p className="mt-3 text-xs text-slate-600">{formatTimestamp(record.updated_at)}</p>
        </Section>
      )}
    </>
  );
}
