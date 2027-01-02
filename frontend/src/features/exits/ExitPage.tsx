// DIS-01: the exit (Table 7.2). No category is pre-selected or marked. Only the fields of the chosen
// category are shown and sent. Before saving, a summary says what ends and that it cannot be undone.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useId, useState } from "react";
import { useForm, type UseFormReturn } from "react-hook-form";
import { Link, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState, type SaveState } from "../../api/saveState";
import { Button, LinkButton, SaveButton } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { ErrorSummary } from "../../components/ErrorSummary";
import { Alert, EmptyState, ErrorState, LoadingState, ServerError } from "../../components/Feedback";
import { Field } from "../../components/Field";
import { SelectInput } from "../../components/inputs";
import { DataList, PageHeader, SaveBar, Section } from "../../components/Layout";
import { UnsavedChanges, useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate, formatTimestamp, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { GuidancePanel } from "../otp/GuidancePanel";
import { careStatus, useAdmission, useVisits } from "../otp/OtpRecordPage";
import { refreshOtpRecord } from "../otp/refresh";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { ConflictReview, useCorrection } from "../shared/correction";
import { describeSpecValue, displaySpecValue, fromRecord, SpecField, summaryFor, toRequest, type FieldSpec, type FormValues } from "../shared/fields";
import { useReferenceSet } from "../shared/reference";
import { DischargeCriteriaPanel } from "../warnings/ChecksPanel";
import { correctExit, exitGuidance, getExit, recordExit, type Exit, type ExitCreate } from "./api";
import { DeathReportSection } from "./DeathReport";

const e = t.exit;

/**
 * Fields recorded only with one category (server rule OTP_EXIT_FIELD_NOT_ALLOWED, mirrored so that
 * the form shows only what belongs to the category; listed under "Backend gaps").
 */
export const CATEGORY_FIELDS: Record<string, string[]> = {
  died: ["cause_of_death_as_recorded"],
  defaulter: ["default_reason_as_recorded", "defaulter_confirmed_on"],
};

const COMMON_SPECS: FieldSpec[] = [
  { name: "exit_date", kind: "date", label: e.date, required: true },
  { name: "discharge_rutf_sachets", kind: "integer", label: e.sachets, unit: t.visit.sachetsUnit },
  { name: "referred_to_sfp", kind: "tri", label: e.referredToSfp },
];

const CATEGORY_SPECS: FieldSpec[] = [
  { name: "cause_of_death_as_recorded", kind: "longtext", label: e.causeOfDeath, maxLength: 500, noHiv: true },
  { name: "default_reason_as_recorded", kind: "longtext", label: e.defaultReason, maxLength: 500, noHiv: true },
  { name: "defaulter_confirmed_on", kind: "date", label: e.confirmedOn, hint: e.confirmedOnHint },
];

const VISIT_SPEC: FieldSpec = { name: "final_visit_id", kind: "choice", label: e.finalVisit };
const ALL_SPECS = [...COMMON_SPECS, VISIT_SPEC, ...CATEGORY_SPECS];

export function categorySpecs(category: string): FieldSpec[] {
  const names = CATEGORY_FIELDS[category] ?? [];
  return CATEGORY_SPECS.filter((spec) => names.includes(spec.name));
}

/** Form values -> request. Fields of another category are sent as null, never as typed. */
export function toExitRequest(values: FormValues): ExitCreate {
  const category = values.exit_category_code ?? "";
  const own = new Set((CATEGORY_FIELDS[category] ?? []).map(String));
  const body = toRequest(ALL_SPECS, values);
  for (const spec of CATEGORY_SPECS) if (!own.has(spec.name)) body[spec.name] = null;
  body.final_visit_id = values.final_visit_id ? values.final_visit_id : null;
  return { ...body, exit_category_code: category } as ExitCreate;
}

export function fromExit(record: Exit): FormValues {
  return {
    ...fromRecord(ALL_SPECS, record as unknown as Record<string, unknown>),
    exit_category_code: record.exit_category.code,
    final_visit_id: record.final_visit_id ?? "",
  };
}

export function emptyExit(): FormValues {
  return {
    exit_category_code: "",
    exit_date: utcToday(),
    final_visit_id: "",
    discharge_rutf_sachets: "",
    referred_to_sfp: "",
    cause_of_death_as_recorded: "",
    default_reason_as_recorded: "",
    defaulter_confirmed_on: "",
  };
}

function CategoryChoice({ form, locked }: { form: UseFormReturn<FormValues>; locked: boolean }) {
  const id = useId();
  const categories = useReferenceSet("ng_otp_exit_category");
  const error = form.formState.errors.exit_category_code?.message;
  return (
    <fieldset id="field-exit_category_code" aria-describedby={`${id}-help`} className="flex flex-col gap-2">
      <legend className="font-semibold">{e.category}</legend>
      <p id={`${id}-help`} className="text-sm text-slate-700">
        {e.categoryHelp}
      </p>
      {error ? <p className="text-sm font-semibold text-danger-700">{error}</p> : null}
      {categories.isPending ? <LoadingState /> : null}
      <div className="flex flex-col gap-2">
        {(categories.data ?? []).map((category) => (
          <label key={category.code} className="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg border border-slate-400 bg-white p-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50">
            <input
              type="radio"
              value={category.code}
              disabled={locked}
              className="mt-0.5 h-5 w-5 accent-brand-700"
              aria-labelledby={`${id}-${category.code}-label`}
              aria-describedby={category.description ? `${id}-${category.code}-description` : undefined}
              {...form.register("exit_category_code", { required: t.errors.field.chooseOne })}
            />
            <span>
              <span id={`${id}-${category.code}-label`} className="font-semibold">
                {category.label}
              </span>
              {category.description ? (
                <span id={`${id}-${category.code}-description`} className="block text-sm text-slate-700">
                  {category.description}
                </span>
              ) : null}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function ExitForm({
  admissionId,
  initial,
  submitLabel,
  state,
  error,
  nothingChanged,
  lockedByDeathReport = false,
  onSubmit,
  onCancel,
  allowLeave,
}: {
  admissionId: string;
  initial: FormValues;
  submitLabel: string;
  state: SaveState;
  error: ApiError | null;
  nothingChanged?: boolean;
  lockedByDeathReport?: boolean;
  onSubmit: (values: FormValues) => void;
  onCancel: () => void;
  allowLeave?: ReturnType<typeof useLeaveAllowed>;
}) {
  const visits = useVisits(admissionId);
  const form = useForm<FormValues>({ defaultValues: initial, mode: "onBlur" });
  const { register, handleSubmit, watch, setFocus, formState } = form;
  const values = watch();
  const category = values.exit_category_code ?? "";
  const ownSpecs = categorySpecs(category);
  const errors = formState.errors as Record<string, { message?: string } | undefined>;
  const summary = [
    ...(errors.exit_category_code?.message ? [{ name: "exit_category_code", message: `${e.category}: ${errors.exit_category_code.message}` }] : []),
    ...summaryFor([...COMMON_SPECS, ...ownSpecs], errors),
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
        <ErrorSummary items={summary} onSelect={(name) => setFocus(name)} />
        {error ? <ServerError error={error} /> : null}
        {nothingChanged ? <Alert tone="info" title={t.correction.nothingChanged} role="status" focus /> : null}
        {lockedByDeathReport ? <Alert tone="neutral" title={e.lockedByDeathReport} /> : null}
        <Section>
          <div className="flex flex-col gap-4">
            <CategoryChoice form={form} locked={lockedByDeathReport} />
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <SpecField spec={COMMON_SPECS[0] as FieldSpec} register={register} errors={formState.errors} values={values} disabled={lockedByDeathReport} />
              <Field label={e.finalVisit} optional>
                {({ id }) => (
                  <SelectInput
                    id={id}
                    blankLabel={t.app.notRecorded}
                    choices={[...(visits.data ?? [])].reverse().map((visit) => ({ code: visit.id, label: `${formatDate(visit.visit_date)}${visit.visit_number ? ` · ${t.otp.visitNumber} ${visit.visit_number}` : ""}` }))}
                    {...register("final_visit_id")}
                  />
                )}
              </Field>
              <SpecField spec={COMMON_SPECS[1] as FieldSpec} register={register} errors={formState.errors} values={values} />
              <div className="md:col-span-2">
                <SpecField spec={COMMON_SPECS[2] as FieldSpec} register={register} errors={formState.errors} values={values} />
              </div>
              {ownSpecs.map((spec) => (
                <div key={spec.name} className="md:col-span-2">
                  <SpecField spec={spec} register={register} errors={formState.errors} values={values} disabled={lockedByDeathReport && spec.name === "defaulter_confirmed_on"} />
                </div>
              ))}
            </div>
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

function ExitSummary({ values, open, state, onConfirm, onCancel }: { values: FormValues | null; open: boolean; state: SaveState; onConfirm: () => void; onCancel: () => void }) {
  const categories = useReferenceSet("ng_otp_exit_category");
  const label = categories.data?.find((item) => item.code === values?.exit_category_code)?.label ?? "";
  const specs = [...COMMON_SPECS, ...categorySpecs(values?.exit_category_code ?? "")];
  const request = values ? (toExitRequest(values) as unknown as Record<string, unknown>) : {};
  return (
    <Dialog open={open} title={e.summaryHeading} onClose={onCancel}>
      <DataList items={[{ term: e.category, value: label }, ...specs.map((spec) => ({ term: spec.label, value: describeSpecValue(spec, request[spec.name]) }))]} />
      <ul className="list-disc pl-6 text-slate-900">
        <li>{e.summaryEnds}</li>
        <li>{e.summaryEpisode}</li>
        <li>{e.summaryFinal}</li>
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={state === "saving"} onClick={onConfirm}>
          {state === "saving" ? t.app.saving : e.confirm}
        </Button>
        <Button onClick={onCancel}>{e.backToForm}</Button>
      </div>
    </Dialog>
  );
}

function ExitView({ record }: { record: Exit }) {
  const values = record as unknown as Record<string, unknown>;
  const own = categorySpecs(record.exit_category.code);
  return (
    <DataList
      items={[
        { term: e.category, value: record.exit_category.label },
        ...COMMON_SPECS.map((spec) => ({ term: spec.label, value: displaySpecValue(spec, values) })),
        ...own.map((spec) => ({ term: spec.label, value: displaySpecValue(spec, values) })),
        ...(record.defaulter_confirmation ? [{ term: e.confirmation, value: e.confirmationStatus[record.defaulter_confirmation] ?? record.defaulter_confirmation }] : []),
      ]}
    />
  );
}

function Hints({ record }: { record: Exit }) {
  if (record.hints.length === 0) return null;
  return (
    <ul className="flex flex-col gap-1">
      {record.hints.map((hint) => (
        <li key={hint.code}>{hint.message}</li>
      ))}
    </ul>
  );
}

function CreateExit({ admissionId, onSaved }: { admissionId: string; onSaved: (record: Exit) => void }) {
  const queryClient = useQueryClient();
  const allowLeaveRef = useLeaveAllowed();
  const [pending, setPending] = useState<FormValues | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (body: ExitCreate) => recordExit(admissionId, body),
    onSuccess: async (record) => {
      allowLeaveRef.current = true;
      setPending(null);
      queryClient.setQueryData(["otp", admissionId, "exit"], record);
      await refreshOtpRecord(queryClient, admissionId);
      onSaved(record);
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setPending(null);
      setError(apiError);
      if (apiError.unconfirmed) await refreshOtpRecord(queryClient, admissionId);
    },
  });
  return (
    <>
      <ExitForm
        admissionId={admissionId}
        initial={emptyExit()}
        submitLabel={e.review}
        state={saveState(mutation)}
        error={error}
        allowLeave={allowLeaveRef}
        onSubmit={(values) => {
          setError(null);
          setPending(values);
        }}
        onCancel={() => history.back()}
      />
      <ExitSummary
        values={pending}
        open={pending !== null}
        state={saveState(mutation)}
        onConfirm={() => {
          if (!pending || mutation.isPending) return;
          mutation.mutate(toExitRequest(pending));
        }}
        onCancel={() => setPending(null)}
      />
    </>
  );
}

function CorrectExit({ record, onDone }: { record: Exit; onDone: (record: Exit) => void }) {
  const queryClient = useQueryClient();
  const categories = useReferenceSet("ng_otp_exit_category");
  const correction = useCorrection<Exit, ExitCreate>({
    record,
    toRequest: (latest) => toExitRequest(fromExit(latest)),
    reload: async () => (await getExit(record.otp_admission_id)) ?? record,
    send: (body) => correctExit(record.id, body),
    onSaved: async (saved) => {
      queryClient.setQueryData(["otp", record.otp_admission_id, "exit"], saved);
      await refreshOtpRecord(queryClient, record.otp_admission_id);
      onDone(saved);
    },
  });
  const byName = Object.fromEntries(ALL_SPECS.map((spec) => [spec.name, spec]));
  const names = Object.fromEntries((categories.data ?? []).map((item) => [item.code, item.label]));
  const locked = Boolean(record.death_report && !record.death_report.withdrawn_on);
  return (
    <>
      <ExitForm
        admissionId={record.otp_admission_id}
        initial={fromExit(record)}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        lockedByDeathReport={locked}
        onSubmit={(values) => correction.submit(toExitRequest(values))}
        onCancel={() => onDone(record)}
      />
      <ConflictReview
        conflict={correction.conflict}
        label={(key) => (key === "exit_category_code" ? e.category : (byName[key as string]?.label ?? String(key)))}
        describe={(key, value) => (key === "exit_category_code" ? (names[String(value)] ?? String(value)) : describeSpecValue(byName[key as string], value))}
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}

/** DIS-01 */
export function ExitPage() {
  const { admissionId = "" } = useParams();
  const access = useAccess();
  const admission = useAdmission(admissionId);
  const exit = useQuery({ queryKey: ["otp", admissionId, "exit"], queryFn: () => getExit(admissionId) });
  const guidance = useQuery({ queryKey: ["guidance", "exit"], queryFn: exitGuidance, staleTime: Infinity });
  const [mode, setMode] = useState<"view" | "correct">("view");
  const [justSaved, setJustSaved] = useState<"created" | "corrected" | null>(null);

  if (admission.isPending || exit.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  if (exit.isError) return <ErrorState error={exit.error} onRetry={() => void exit.refetch()} />;
  const record = exit.data;
  const status = careStatus(admission.data);

  return (
    <>
      <PageHeader title={t.titles.exit} actions={<LinkButton to={`/app/otp/${admissionId}`}>{t.otp.backToRecord}</LinkButton>}>
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      {record === null && status === "active" && access.can("otp.exits.create") ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <CreateExit admissionId={admissionId} onSaved={() => setJustSaved("created")} />
          </div>
          <div className="flex flex-col gap-4">
            <GuidancePanel title={e.guidance} query={guidance} />
            <DischargeCriteriaPanel admissionId={admissionId} />
          </div>
        </div>
      ) : null}
      {record === null && status !== "active" ? (
        <Section>
          <EmptyState>{status === "transferred" ? e.transferredNoExit : e.none}</EmptyState>
        </Section>
      ) : null}
      {record ? (
        <div className="flex flex-col gap-4">
          {justSaved ? (
            <Alert tone="success" title={justSaved === "created" ? e.saved : t.app.saved} role="status" focus>
              {justSaved === "created" ? (
                <p>{record.episode_closed_by_exit ? e.episodeClosed : e.episodeOpen}</p>
              ) : null}
            </Alert>
          ) : null}
          {mode === "correct" ? (
            <CorrectExit
              record={record}
              onDone={() => {
                setMode("view");
                setJustSaved("corrected");
              }}
            />
          ) : (
            <Section
              title={e.recorded}
              actions={
                access.can("otp.exits.correct") ? (
                  <Button
                    onClick={() => {
                      setJustSaved(null);
                      setMode("correct");
                    }}
                  >
                    {t.correction.correct}
                  </Button>
                ) : null
              }
            >
              <ExitView record={record} />
              <div className="mt-3">
                <Hints record={record} />
              </div>
              <p className="mt-3 text-xs text-slate-600">{formatTimestamp(record.updated_at)}</p>
            </Section>
          )}
          {record.exit_category.code === "defaulter" ? <DeathReportSection record={record} /> : null}
          {status !== "active" ? (
            <p>
              <Link to={`/app/patients/${admission.data.patient.id}`} className="text-brand-800 underline">
                {e.openPatient}
              </Link>
            </p>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
