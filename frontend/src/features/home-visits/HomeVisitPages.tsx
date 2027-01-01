// HV-01 list for an admission, HV-02 request or record one already made, HV-03 one home visit with
// its result, cancellation and correction. Reasons are never pre-selected.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState, type ReactNode } from "react";
import { Controller, useForm, type Control, type Path, type FieldErrors, type UseFormRegister } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState, type SaveState } from "../../api/saveState";
import { Button, LinkButton, SaveButton } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { ErrorSummary } from "../../components/ErrorSummary";
import { Alert, EmptyState, ErrorState, LoadingState, ServerError } from "../../components/Feedback";
import { DataList, PageHeader, SaveBar, Section } from "../../components/Layout";
import { UnsavedChanges, useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate, formatTimestamp, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { careStatus, useAdmission } from "../otp/OtpRecordPage";
import { refreshOtpRecord } from "../otp/refresh";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { CheckList } from "../shared/CheckList";
import { ConflictReview, describeValue, useCorrection } from "../shared/correction";
import { SpecField, summaryFor, toRequest, type FieldSpec } from "../shared/fields";
import { useReferenceSet } from "../shared/reference";
import {
  cancelHomeVisit,
  correctHomeVisit,
  getHomeVisit,
  listAdmissionHomeVisits,
  recordHomeVisitResult,
  requestHomeVisit,
  type HomeVisit,
  type HomeVisitCorrection,
  type HomeVisitCreate,
} from "./api";

const h = t.homeVisit;

export interface HomeVisitValues extends Record<string, unknown> {
  requested_on: string;
  reason_codes: string[];
  request_note_as_recorded: string;
  assigned_to_name_as_recorded: string;
  visited_on: string;
  visited_by_name_as_recorded: string;
  child_status: string;
  findings_as_recorded: string;
  agreed_plan_as_recorded: string;
  absence_reason_codes: string[];
  cancelled_on: string;
  cancellation_reason_as_recorded: string;
}

const REQUEST_SPECS: FieldSpec[] = [
  { name: "requested_on", kind: "date", label: h.requestedOn, required: true },
  { name: "assigned_to_name_as_recorded", kind: "text", label: h.assignedTo, maxLength: 200 },
  { name: "request_note_as_recorded", kind: "longtext", label: h.requestNote, maxLength: 1000, noHiv: true },
];

const RESULT_SPECS: FieldSpec[] = [
  { name: "visited_on", kind: "date", label: h.visitedOn, required: true },
  { name: "visited_by_name_as_recorded", kind: "text", label: h.visitedBy, maxLength: 200, required: true },
  { name: "findings_as_recorded", kind: "longtext", label: h.findings, maxLength: 1000, noHiv: true },
  { name: "agreed_plan_as_recorded", kind: "longtext", label: h.agreedPlan, maxLength: 1000, noHiv: true },
];

const CANCEL_SPECS: FieldSpec[] = [
  { name: "cancelled_on", kind: "date", label: h.cancelledOn, required: true },
  { name: "cancellation_reason_as_recorded", kind: "longtext", label: h.cancelReason, maxLength: 500, required: true, noHiv: true },
];

export const CHILD_STATUSES = ["alive", "died", "not_known"] as const;

export function emptyHomeVisit(): HomeVisitValues {
  return {
    requested_on: utcToday(),
    reason_codes: [],
    request_note_as_recorded: "",
    assigned_to_name_as_recorded: "",
    visited_on: "",
    visited_by_name_as_recorded: "",
    child_status: "",
    findings_as_recorded: "",
    agreed_plan_as_recorded: "",
    absence_reason_codes: [],
    cancelled_on: "",
    cancellation_reason_as_recorded: "",
  };
}

type Strings = Record<string, string>;

/** Form values -> request. Result fields are sent only for a visit already made. */
export function toHomeVisitCreate(values: HomeVisitValues, alreadyMade: boolean): HomeVisitCreate {
  const request = toRequest(REQUEST_SPECS, values as unknown as Strings);
  const body: HomeVisitCreate = { ...(request as Pick<HomeVisitCreate, "requested_on">), reason_codes: values.reason_codes } as HomeVisitCreate;
  if (alreadyMade) {
    Object.assign(body, toRequest(RESULT_SPECS, values as unknown as Strings), {
      child_status: values.child_status ? (values.child_status as HomeVisitCreate["child_status"]) : null,
      absence_reason_codes: values.absence_reason_codes,
    });
  }
  return body;
}

/** The request form of a saved home visit for its status (what a correction may contain). */
export function homeVisitAsRequest(record: HomeVisit): Partial<HomeVisitCorrection> {
  const out: Record<string, unknown> = {
    requested_on: record.requested_on,
    reason_codes: record.reasons.map((reason) => reason.code),
    request_note_as_recorded: record.request_note_as_recorded,
    assigned_to_name_as_recorded: record.assigned_to_name_as_recorded,
  };
  if (record.status === "completed") {
    Object.assign(out, {
      visited_on: record.visited_on,
      visited_by_name_as_recorded: record.visited_by_name_as_recorded,
      child_status: record.child_status,
      findings_as_recorded: record.findings_as_recorded,
      agreed_plan_as_recorded: record.agreed_plan_as_recorded,
      absence_reason_codes: record.absence_reasons.map((reason) => reason.code),
    });
  }
  if (record.status === "cancelled") {
    Object.assign(out, { cancelled_on: record.cancelled_on, cancellation_reason_as_recorded: record.cancellation_reason_as_recorded });
  }
  return out as Partial<HomeVisitCorrection>;
}

export function fromHomeVisit(record: HomeVisit): HomeVisitValues {
  return {
    ...emptyHomeVisit(),
    requested_on: record.requested_on,
    reason_codes: record.reasons.map((reason) => reason.code),
    request_note_as_recorded: record.request_note_as_recorded ?? "",
    assigned_to_name_as_recorded: record.assigned_to_name_as_recorded ?? "",
    visited_on: record.visited_on ?? "",
    visited_by_name_as_recorded: record.visited_by_name_as_recorded ?? "",
    child_status: record.child_status ?? "",
    findings_as_recorded: record.findings_as_recorded ?? "",
    agreed_plan_as_recorded: record.agreed_plan_as_recorded ?? "",
    absence_reason_codes: record.absence_reasons.map((reason) => reason.code),
    cancelled_on: record.cancelled_on ?? "",
    cancellation_reason_as_recorded: record.cancellation_reason_as_recorded ?? "",
  };
}

/** The correction request for the status: only the parts that belong to it. */
export function toHomeVisitCorrection(values: HomeVisitValues, status: HomeVisit["status"]): Partial<HomeVisitCorrection> {
  const out: Record<string, unknown> = { ...toRequest(REQUEST_SPECS, values as unknown as Strings), reason_codes: values.reason_codes };
  if (status === "completed") {
    Object.assign(out, toRequest(RESULT_SPECS, values as unknown as Strings), { child_status: values.child_status || null, absence_reason_codes: values.absence_reason_codes });
  }
  if (status === "cancelled") Object.assign(out, toRequest(CANCEL_SPECS, values as unknown as Strings));
  return out as Partial<HomeVisitCorrection>;
}

function ChildStatus({ register, error }: { register: UseFormRegister<HomeVisitValues>; error?: string }) {
  return (
    <fieldset id="field-child_status" className="flex flex-col gap-1">
      <legend className="font-semibold">{h.childStatus}</legend>
      {error ? <p className="text-sm font-semibold text-danger-700">{error}</p> : null}
      <div className="flex flex-wrap gap-2">
        {CHILD_STATUSES.map((status) => (
          <label key={status} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-slate-400 bg-white px-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50">
            <input type="radio" value={status} className="h-5 w-5 accent-brand-700" {...register("child_status", { required: t.errors.field.chooseOne })} />
            {h.status[status]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Reasons({ control, name, legend, set, required }: { control: Control<HomeVisitValues>; name: "reason_codes" | "absence_reason_codes"; legend: string; set: string; required?: boolean }) {
  const choices = useReferenceSet(set);
  return (
    <Controller
      control={control}
      name={name}
      rules={{ validate: (value) => !required || (value as string[]).length > 0 || t.errors.field.chooseOne }}
      render={({ field, fieldState }) => (
        <CheckList name={name} legend={legend} choices={choices.data ?? []} value={field.value as string[]} onChange={field.onChange} error={fieldState.error?.message} />
      )}
    />
  );
}

function SpecGrid({ specs, register, errors, values }: { specs: FieldSpec[]; register: UseFormRegister<HomeVisitValues>; errors: FieldErrors<HomeVisitValues>; values: Record<string, string | undefined> }) {
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {specs.map((spec) => (
        <div key={spec.name} className={spec.kind === "longtext" ? "md:col-span-2" : ""}>
          <SpecField spec={spec} register={register} errors={errors} values={values} />
        </div>
      ))}
    </div>
  );
}

function HomeVisitForm({
  initial,
  parts,
  submitLabel,
  state,
  error,
  nothingChanged,
  onSubmit,
  onCancel,
  allowLeave,
  intro,
}: {
  initial: HomeVisitValues;
  parts: { request?: boolean; result?: boolean; cancel?: boolean };
  submitLabel: string;
  state: SaveState;
  error: ApiError | null;
  nothingChanged?: boolean;
  onSubmit: (values: HomeVisitValues) => void;
  onCancel: () => void;
  allowLeave?: ReturnType<typeof useLeaveAllowed>;
  intro?: ReactNode;
}) {
  const form = useForm<HomeVisitValues>({ defaultValues: initial, mode: "onBlur" });
  const { register, handleSubmit, watch, control, setFocus, formState } = form;
  const values = watch() as unknown as Record<string, string | undefined>;
  const errors = formState.errors as Record<string, { message?: string } | undefined>;
  const specs = [...(parts.request ? REQUEST_SPECS : []), ...(parts.result ? RESULT_SPECS : []), ...(parts.cancel ? CANCEL_SPECS : [])];
  const summary = [
    ...summaryFor(specs, errors),
    ...(errors.reason_codes?.message ? [{ name: "reason_codes", message: `${h.reasons}: ${errors.reason_codes.message}` }] : []),
    ...(errors.child_status?.message ? [{ name: "child_status", message: `${h.childStatus}: ${errors.child_status.message}` }] : []),
  ];
  return (
    <>
      <UnsavedChanges when={formState.isDirty} allowed={allowLeave} />
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={handleSubmit((formValues) => {
          if (state === "saving") return;
          onSubmit(formValues);
        })}
      >
        <ErrorSummary
          items={summary}
          onSelect={(name) => {
            const element = document.getElementById(`field-${name}`);
            if (name === "reason_codes" || name === "child_status") element?.querySelector("input")?.focus();
            else setFocus(name as Path<HomeVisitValues>);
          }}
        />
        {error ? <ServerError error={error} /> : null}
        {nothingChanged ? <Alert tone="info" title={t.correction.nothingChanged} role="status" focus /> : null}
        {intro}
        {parts.request ? (
          <Section title={h.requestSection}>
            <div className="flex flex-col gap-4">
              <Reasons control={control} name="reason_codes" legend={h.reasons} set="ng_home_visit_reason" required />
              <SpecGrid specs={REQUEST_SPECS} register={register} errors={formState.errors} values={values} />
            </div>
          </Section>
        ) : null}
        {parts.result ? (
          <Section title={h.resultSection}>
            <div className="flex flex-col gap-4">
              <SpecGrid specs={RESULT_SPECS.slice(0, 2)} register={register} errors={formState.errors} values={values} />
              <ChildStatus register={register} error={errors.child_status?.message} />
              <SpecGrid specs={RESULT_SPECS.slice(2)} register={register} errors={formState.errors} values={values} />
              <Reasons control={control} name="absence_reason_codes" legend={h.absenceReasons} set="ng_non_attendance_reason" />
            </div>
          </Section>
        ) : null}
        {parts.cancel ? (
          <Section title={h.cancelSection}>
            <SpecGrid specs={CANCEL_SPECS} register={register} errors={formState.errors} values={values} />
          </Section>
        ) : null}
        <SaveBar>
          <SaveButton state={state} label={submitLabel} />
          <Button onClick={onCancel}>{t.app.cancel}</Button>
        </SaveBar>
      </form>
    </>
  );
}

function statusLine(visit: Pick<HomeVisit, "status" | "requested_on" | "visited_on" | "cancelled_on">): string {
  if (visit.status === "completed") return `${h.statusLabel.completed} ${formatDate(visit.visited_on)}`;
  if (visit.status === "cancelled") return `${h.statusLabel.cancelled} ${formatDate(visit.cancelled_on)}`;
  return `${h.statusLabel.requested} ${formatDate(visit.requested_on)}`;
}

/** HV-01 */
export function AdmissionHomeVisitsPage() {
  const { admissionId = "" } = useParams();
  const access = useAccess();
  const admission = useAdmission(admissionId);
  const visits = useQuery({ queryKey: ["otp", admissionId, "home-visits"], queryFn: () => listAdmissionHomeVisits(admissionId) });
  if (admission.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  const active = careStatus(admission.data) === "active";
  return (
    <>
      <PageHeader
        title={t.titles.homeVisits}
        actions={
          <>
            {active && access.can("otp.home_visits.create") ? (
              <LinkButton to={`/app/otp/${admissionId}/home-visits/new`} variant="primary">
                {t.otp.requestHomeVisit}
              </LinkButton>
            ) : null}
            <LinkButton to={`/app/otp/${admissionId}`}>{t.otp.backToRecord}</LinkButton>
          </>
        }
      >
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <Section>
        {visits.isPending ? <LoadingState /> : null}
        {visits.isError ? <ErrorState error={visits.error} onRetry={() => void visits.refetch()} /> : null}
        {visits.data && visits.data.length === 0 ? <EmptyState>{h.none}</EmptyState> : null}
        {visits.data && visits.data.length > 0 ? (
          <ul className="flex flex-col divide-y divide-slate-200">
            {visits.data.map((visit) => (
              <li key={visit.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                <Link to={`/app/home-visits/${visit.id}`} className="font-semibold text-brand-800 underline">
                  {statusLine(visit)}
                </Link>
                <span className="text-slate-800">{visit.reasons.map((reason) => reason.label).join(", ")}</span>
              </li>
            ))}
          </ul>
        ) : null}
      </Section>
    </>
  );
}

/** HV-02 */
export function HomeVisitNewPage() {
  const { admissionId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const admission = useAdmission(admissionId);
  const allowLeaveRef = useLeaveAllowed();
  const [alreadyMade, setAlreadyMade] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (body: HomeVisitCreate) => requestHomeVisit(admissionId, body),
    onSuccess: async (saved) => {
      allowLeaveRef.current = true;
      await refreshOtpRecord(queryClient, admissionId);
      await queryClient.invalidateQueries({ queryKey: ["home"] });
      navigate(`/app/home-visits/${saved.id}`);
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await refreshOtpRecord(queryClient, admissionId);
    },
  });
  if (admission.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  return (
    <>
      <PageHeader title={alreadyMade ? h.recordMadeHeading : h.requestHeading}>
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <fieldset className="mb-4 flex flex-wrap gap-2">
        <legend className="mb-1 font-semibold">{h.kind}</legend>
        {[false, true].map((made) => (
          <label key={String(made)} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-slate-400 bg-white px-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50">
            <input type="radio" name="home-visit-kind" className="h-5 w-5 accent-brand-700" checked={alreadyMade === made} onChange={() => setAlreadyMade(made)} />
            {made ? h.kindMade : h.kindRequest}
          </label>
        ))}
      </fieldset>
      {error?.code === "OTP_HOME_VISIT_ALREADY_REQUESTED" ? (
        <p className="mb-2">
          <Link to={`/app/otp/${admissionId}/home-visits`} className="text-brand-800 underline">
            {h.openExisting}
          </Link>
        </p>
      ) : null}
      <HomeVisitForm
        key={String(alreadyMade)}
        initial={alreadyMade ? { ...emptyHomeVisit(), visited_on: utcToday() } : emptyHomeVisit()}
        parts={{ request: true, result: alreadyMade }}
        submitLabel={alreadyMade ? h.submitMade : h.submitRequest}
        state={saveState(mutation)}
        error={error}
        allowLeave={allowLeaveRef}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(toHomeVisitCreate(values, alreadyMade));
        }}
        onCancel={() => navigate(`/app/otp/${admissionId}`)}
      />
    </>
  );
}

function hintLink(visit: HomeVisit, code: string): string {
  if (code === "RECORD_DEATH_IN_TRANSIT" && visit.component_transfer_id) return `/app/transfers/${visit.component_transfer_id}`;
  return `/app/otp/${visit.otp_admission_id}/exit`;
}

function ResultDialog({ visit, open, onClose }: { visit: HomeVisit; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (values: HomeVisitValues) => {
      const result = toRequest(RESULT_SPECS, values as unknown as Strings);
      return recordHomeVisitResult(visit.id, {
        ...(result as { visited_on: string; visited_by_name_as_recorded: string }),
        child_status: values.child_status as "alive" | "died" | "not_known",
        absence_reason_codes: values.absence_reason_codes,
      });
    },
    onSuccess: async (saved) => {
      queryClient.setQueryData(["home-visit", visit.id], saved);
      await refreshOtpRecord(queryClient, visit.otp_admission_id);
      onClose();
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await queryClient.invalidateQueries({ queryKey: ["home-visit", visit.id] });
    },
  });
  return (
    <Dialog open={open} title={h.resultHeading} onClose={onClose}>
      <HomeVisitForm
        initial={{ ...fromHomeVisit(visit), visited_on: utcToday() }}
        parts={{ result: true }}
        submitLabel={h.submitResult}
        state={saveState(mutation)}
        error={error}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(values);
        }}
        onCancel={onClose}
      />
    </Dialog>
  );
}

function CancelDialog({ visit, open, onClose }: { visit: HomeVisit; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (values: HomeVisitValues) => cancelHomeVisit(visit.id, { cancelled_on: values.cancelled_on, cancellation_reason_as_recorded: values.cancellation_reason_as_recorded.trim() }),
    onSuccess: async (saved) => {
      queryClient.setQueryData(["home-visit", visit.id], saved);
      await refreshOtpRecord(queryClient, visit.otp_admission_id);
      onClose();
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  return (
    <Dialog open={open} title={h.cancelHeading} onClose={onClose}>
      <HomeVisitForm
        initial={{ ...fromHomeVisit(visit), cancelled_on: utcToday() }}
        parts={{ cancel: true }}
        submitLabel={h.submitCancel}
        state={saveState(mutation)}
        error={error}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(values);
        }}
        onCancel={onClose}
      />
    </Dialog>
  );
}

function CorrectHomeVisit({ visit, onDone }: { visit: HomeVisit; onDone: () => void }) {
  const queryClient = useQueryClient();
  const reasons = useReferenceSet("ng_home_visit_reason");
  const absences = useReferenceSet("ng_non_attendance_reason");
  const correction = useCorrection<HomeVisit, Record<string, unknown>>({
    record: visit,
    toRequest: (latest) => homeVisitAsRequest(latest) as Record<string, unknown>,
    reload: () => getHomeVisit(visit.id),
    send: (body) => correctHomeVisit(visit.id, body as unknown as HomeVisitCorrection),
    onSaved: async (saved) => {
      queryClient.setQueryData(["home-visit", visit.id], saved);
      await refreshOtpRecord(queryClient, visit.otp_admission_id);
      onDone();
    },
  });
  const specs = [...REQUEST_SPECS, ...RESULT_SPECS, ...CANCEL_SPECS];
  const labels: Record<string, string> = { ...Object.fromEntries(specs.map((spec) => [spec.name, spec.label])), reason_codes: h.reasons, absence_reason_codes: h.absenceReasons, child_status: h.childStatus };
  const names = { ...Object.fromEntries([...(reasons.data ?? []), ...(absences.data ?? [])].map((item) => [item.code, item.label])), ...h.status };
  return (
    <>
      <HomeVisitForm
        initial={fromHomeVisit(visit)}
        parts={{ request: true, result: visit.status === "completed", cancel: visit.status === "cancelled" }}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        onSubmit={(values) => correction.submit(toHomeVisitCorrection(values, visit.status) as Record<string, unknown>)}
        onCancel={onDone}
      />
      <ConflictReview
        conflict={correction.conflict}
        label={(key) => labels[key as string] ?? String(key)}
        describe={(_key, value) => describeValue(value, names)}
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}

/** HV-03 */
export function HomeVisitPage() {
  const { homeVisitId = "" } = useParams();
  const access = useAccess();
  const query = useQuery({ queryKey: ["home-visit", homeVisitId], queryFn: () => getHomeVisit(homeVisitId) });
  const [dialog, setDialog] = useState<"result" | "cancel" | null>(null);
  const [editing, setEditing] = useState(false);
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const visit = query.data;
  const caregiver = visit.primary_caregiver;
  const requested = visit.status === "requested";
  return (
    <>
      <PageHeader title={t.titles.homeVisit} actions={<LinkButton to={`/app/otp/${visit.otp_admission_id}`}>{t.otp.backToRecord}</LinkButton>}>
        <p className="text-lg text-slate-800">{fullName(visit.child)}</p>
        <p className="mt-1 inline-block rounded-full border border-slate-400 px-3 py-0.5 text-sm font-semibold">{h.statusLabel[visit.status]}</p>
      </PageHeader>
      <div className="flex flex-col gap-4">
        {visit.hints.length > 0 ? (
          <Alert tone="neutral" title={h.hintsHeading}>
            <ul className="flex flex-col gap-1">
              {visit.hints.map((hint) => (
                <li key={hint.code}>
                  <Link to={hintLink(visit, hint.code)} className="text-brand-800 underline">
                    {hint.message}
                  </Link>
                </li>
              ))}
            </ul>
          </Alert>
        ) : null}
        <Section title={h.caregiver}>
          {caregiver ? (
            <DataList
              items={[
                { term: t.patient.caregivers, value: fullName(caregiver) },
                {
                  term: t.patient.phone,
                  value: caregiver.phone_number ? (
                    <a href={`tel:${caregiver.phone_number}`} className="text-brand-800 underline">
                      {h.call} {caregiver.phone_number}
                    </a>
                  ) : (
                    ""
                  ),
                },
                { term: t.otp.site, value: visit.service_location.name },
                { term: t.admission.registrationNumber, value: visit.otp_registration_number ?? "" },
              ]}
            />
          ) : (
            <EmptyState>{h.noCaregiver}</EmptyState>
          )}
        </Section>
        {editing ? (
          <CorrectHomeVisit visit={visit} onDone={() => setEditing(false)} />
        ) : (
          <Section
            title={h.details}
            actions={
              <>
                {requested && access.can("otp.home_visits.create") ? (
                  <>
                    <Button variant="primary" onClick={() => setDialog("result")}>
                      {h.recordResult}
                    </Button>
                    <Button onClick={() => setDialog("cancel")}>{h.cancel}</Button>
                  </>
                ) : null}
                {access.can("otp.home_visits.correct") ? <Button onClick={() => setEditing(true)}>{t.correction.correct}</Button> : null}
              </>
            }
          >
            <DataList
              items={[
                { term: h.requestedOn, value: formatDate(visit.requested_on) },
                { term: h.reasons, value: visit.reasons.map((reason) => reason.label).join(", ") },
                { term: h.assignedTo, value: visit.assigned_to_name_as_recorded ?? "" },
                { term: h.requestNote, value: visit.request_note_as_recorded ?? "" },
                ...(visit.status === "completed"
                  ? [
                      { term: h.visitedOn, value: formatDate(visit.visited_on) },
                      { term: h.visitedBy, value: visit.visited_by_name_as_recorded ?? "" },
                      { term: h.childStatus, value: visit.child_status ? (h.status[visit.child_status] ?? visit.child_status) : "" },
                      { term: h.findings, value: visit.findings_as_recorded ?? "" },
                      { term: h.agreedPlan, value: visit.agreed_plan_as_recorded ?? "" },
                      { term: h.absenceReasons, value: visit.absence_reasons.map((reason) => reason.label).join(", ") },
                    ]
                  : []),
                ...(visit.status === "cancelled"
                  ? [
                      { term: h.cancelledOn, value: formatDate(visit.cancelled_on) },
                      { term: h.cancelReason, value: visit.cancellation_reason_as_recorded ?? "" },
                    ]
                  : []),
              ]}
            />
            <p className="mt-3 text-xs text-slate-600">{formatTimestamp(visit.updated_at)}</p>
          </Section>
        )}
      </div>
      <ResultDialog visit={visit} open={dialog === "result"} onClose={() => setDialog(null)} />
      <CancelDialog visit={visit} open={dialog === "cancel"} onClose={() => setDialog(null)} />
    </>
  );
}
