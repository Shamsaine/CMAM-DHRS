// REF-01: the transfer form (slip), for a transfer from OTP, a recorded refusal, or the return from
// stabilisation care to OTP. Destination: a site in the system or a facility name as written,
// exactly one. Reasons come from the API; free text only where no list is printed (OTP to OTP).
import type { ReactNode } from "react";
import { Controller, useForm, type Path, type UseFormReturn } from "react-hook-form";
import type { ApiError } from "../../api/errors";
import type { SaveState } from "../../api/saveState";
import { useFacilities } from "../../app/AppLayout";
import { Button, SaveButton } from "../../components/Button";
import { ErrorSummary } from "../../components/ErrorSummary";
import { Alert, ServerError } from "../../components/Feedback";
import { Field, inputClass } from "../../components/Field";
import { SelectInput, TextArea, TextInput } from "../../components/inputs";
import { SaveBar, Section } from "../../components/Layout";
import { UnsavedChanges, useLeaveAllowed } from "../../components/UnsavedChanges";
import { displayDecimal } from "../../lib/decimals";
import { formatDate, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import type { Visit } from "../otp/api";
import { CheckList } from "../shared/CheckList";
import { SpecField, summaryFor, toRequest, type FieldSpec } from "../shared/fields";
import { useReferenceSet } from "../shared/reference";
import type { TransferSlip } from "./api";

const r = t.transfer;

export type Movement = "to_inpatient" | "to_otp" | "refusal" | "return_to_otp" | "correction";

/** Reason lists per movement, as the server defines them (null: no list printed, free text). */
export const REASON_SET: Record<Exclude<Movement, "correction">, string | null> = {
  to_inpatient: "ng_transfer_reason_to_inpatient",
  refusal: "ng_transfer_reason_to_inpatient",
  to_otp: null,
  return_to_otp: "ng_transfer_reason_to_outpatient",
};

export const OTHER_REASON = "other";

export interface TransferValues extends Record<string, unknown> {
  transfer_date: string;
  destination_mode: "" | "registered" | "written";
  destination_location_id: string;
  destination_name_as_recorded: string;
  reason_codes: string[];
  other_reason_as_recorded: string;
  weight_kg: string;
  height_length_cm: string;
  muac_mm: string;
  wfh_value: string;
  wfh_reference_standard: string;
  oedema_code: string;
  appetite_test_code: string;
  treatment_given_as_recorded: string;
  comments_as_recorded: string;
  transport_as_recorded: string;
  receiving_facility_called: string;
  refusal_reason_as_recorded: string;
  follow_up_visit_id: string;
  cancellation_reason_as_recorded: string;
  outcome_date: string;
}

export const CONDITION_SPECS: FieldSpec[] = [
  { name: "weight_kg", kind: "decimal", places: 3, label: t.admission.weight, unit: "kg" },
  { name: "height_length_cm", kind: "decimal", places: 2, label: t.admission.height, unit: "cm" },
  { name: "muac_mm", kind: "muac", label: t.admission.muac },
  { name: "oedema_code", kind: "choice", label: t.admission.oedema, set: "ng_otp_oedema_grade", recordKey: "oedema" },
  { name: "wfh_value", kind: "decimal", places: 3, label: t.admission.wfh },
  { name: "wfh_reference_standard", kind: "wfhStandard", label: t.admission.wfhStandard },
  { name: "appetite_test_code", kind: "choice", label: t.visit.rutfTest, set: "ng_otp_rutf_test", recordKey: "appetite_test" },
];

export const TEXT_SPECS: FieldSpec[] = [
  { name: "treatment_given_as_recorded", kind: "longtext", label: r.treatmentGiven, maxLength: 1000, noHiv: true },
  { name: "comments_as_recorded", kind: "longtext", label: r.comments, maxLength: 1000, noHiv: true },
  { name: "transport_as_recorded", kind: "text", label: r.transport, maxLength: 500, noHiv: true },
  { name: "receiving_facility_called", kind: "tri", label: r.called },
];

const DATE_SPEC: FieldSpec = { name: "transfer_date", kind: "date", label: r.date, required: true };
const REFUSAL_SPEC: FieldSpec = { name: "refusal_reason_as_recorded", kind: "longtext", label: r.refusalReason, maxLength: 500, noHiv: true };
const CANCEL_REASON_SPEC: FieldSpec = { name: "cancellation_reason_as_recorded", kind: "longtext", label: r.cancelReason, maxLength: 500, noHiv: true, required: true };
const OUTCOME_DATE_SPEC: FieldSpec = { name: "outcome_date", kind: "date", label: r.outcomeDate, required: true };

type Strings = Record<string, string>;

export function emptyTransfer(): TransferValues {
  return {
    transfer_date: utcToday(),
    destination_mode: "",
    destination_location_id: "",
    destination_name_as_recorded: "",
    reason_codes: [],
    other_reason_as_recorded: "",
    weight_kg: "",
    height_length_cm: "",
    muac_mm: "",
    wfh_value: "",
    wfh_reference_standard: "",
    oedema_code: "",
    appetite_test_code: "",
    treatment_given_as_recorded: "",
    comments_as_recorded: "",
    transport_as_recorded: "",
    receiving_facility_called: "",
    refusal_reason_as_recorded: "",
    follow_up_visit_id: "",
    cancellation_reason_as_recorded: "",
    outcome_date: "",
  };
}

/** The common part of every transfer request. Exactly one destination is sent; the other is null. */
export function transferCommon(values: TransferValues, reasonSet: string | null): Record<string, unknown> {
  const strings = values as unknown as Strings;
  const hasOther = reasonSet === null || values.reason_codes.includes(OTHER_REASON);
  const other = values.other_reason_as_recorded.trim();
  return {
    transfer_date: values.transfer_date,
    reason_codes: reasonSet === null ? [] : values.reason_codes,
    other_reason_as_recorded: hasOther && other ? other : null,
    ...toRequest([...CONDITION_SPECS, ...TEXT_SPECS], strings),
    destination_location_id: values.destination_mode === "registered" && values.destination_location_id ? values.destination_location_id : null,
    destination_name_as_recorded: values.destination_mode === "written" ? values.destination_name_as_recorded.trim() || null : null,
  };
}

/** Form values -> the request for the movement. */
export function toTransferRequest(values: TransferValues, movement: Exclude<Movement, "correction">): Record<string, unknown> {
  const body = transferCommon(values, REASON_SET[movement]);
  const visit = values.follow_up_visit_id ? values.follow_up_visit_id : null;
  if (movement === "to_inpatient") return { ...body, to_component_code: "inpatient_care", follow_up_visit_id: visit };
  if (movement === "to_otp") return { ...body, to_component_code: "outpatient_care", follow_up_visit_id: visit };
  if (movement === "refusal") {
    const reason = values.refusal_reason_as_recorded.trim();
    return { ...body, refusal_reason_as_recorded: reason || null, follow_up_visit_id: visit };
  }
  return body;
}

/** The reason list of a saved slip: the server knows the movement from its components. */
export function reasonSetOf(slip: Pick<TransferSlip, "from_component_code" | "to_component_code">): string | null {
  if (slip.from_component_code === "outpatient_care" && slip.to_component_code === "inpatient_care") return REASON_SET.to_inpatient;
  if (slip.from_component_code === "inpatient_care" && slip.to_component_code === "outpatient_care") return REASON_SET.return_to_otp;
  return null;
}

/** A saved slip back into the form (for corrections). */
export function fromSlip(slip: TransferSlip): TransferValues {
  const condition = slip.condition_on_transfer;
  const value = (text: string | null | undefined) => text ?? "";
  return {
    ...emptyTransfer(),
    transfer_date: slip.transfer_date,
    destination_mode: slip.destination ? (slip.destination.registered ? "registered" : "written") : "",
    destination_location_id: slip.destination?.registered ? value(slip.destination.location_id) : "",
    destination_name_as_recorded: slip.destination && !slip.destination.registered ? slip.destination.name : "",
    reason_codes: slip.reasons.map((reason) => reason.code),
    other_reason_as_recorded: value(slip.other_reason_as_recorded),
    weight_kg: condition.weight_kg ? displayDecimal(condition.weight_kg) : "",
    height_length_cm: condition.height_length_cm ? displayDecimal(condition.height_length_cm) : "",
    muac_mm: condition.muac_mm !== null ? String(condition.muac_mm) : "",
    wfh_value: condition.wfh_value ? displayDecimal(condition.wfh_value) : "",
    wfh_reference_standard: value(condition.wfh_reference_standard),
    oedema_code: condition.oedema?.code ?? "",
    appetite_test_code: condition.appetite_test?.code ?? "",
    treatment_given_as_recorded: value(slip.treatment_given_as_recorded),
    comments_as_recorded: value(slip.comments_as_recorded),
    transport_as_recorded: value(slip.transport_as_recorded),
    receiving_facility_called: slip.receiving_facility_called === true ? "yes" : slip.receiving_facility_called === false ? "no" : "",
    refusal_reason_as_recorded: value(slip.refusal_reason_as_recorded),
    cancellation_reason_as_recorded: value(slip.cancellation_reason_as_recorded),
    outcome_date: value(slip.outcome_date),
  };
}

/** The correction request for a slip in its status: status fields only where they belong. */
export function toTransferCorrection(values: TransferValues, slip: Pick<TransferSlip, "status" | "from_component_code" | "to_component_code">): Record<string, unknown> {
  const body = transferCommon(values, reasonSetOf(slip));
  if (slip.status === "refused") body.refusal_reason_as_recorded = values.refusal_reason_as_recorded.trim() || null;
  if (slip.status === "cancelled") body.cancellation_reason_as_recorded = values.cancellation_reason_as_recorded.trim() || null;
  if (["arrived", "not_arrived", "died_in_transit", "cancelled"].includes(slip.status)) body.outcome_date = values.outcome_date || null;
  return body;
}

export const TRANSFER_LABELS: Record<string, string> = {
  transfer_date: r.date,
  destination_location_id: r.destinationSite,
  destination_name_as_recorded: r.destinationName,
  reason_codes: r.reasons,
  other_reason_as_recorded: r.otherReason,
  refusal_reason_as_recorded: r.refusalReason,
  cancellation_reason_as_recorded: r.cancelReason,
  outcome_date: r.outcomeDate,
  ...Object.fromEntries([...CONDITION_SPECS, ...TEXT_SPECS].map((spec) => [spec.name, spec.label])),
};

function Destination({ form, requiredSite }: { form: UseFormReturn<TransferValues>; requiredSite?: boolean }) {
  const facilities = useFacilities();
  const { register, watch, formState } = form;
  const mode = watch("destination_mode");
  const errors = formState.errors;
  return (
    <fieldset id="field-destination_mode" className="flex flex-col gap-2">
      <legend className="font-semibold">{r.destination}</legend>
      <p className="text-sm text-slate-700">{requiredSite ? r.destinationSiteOnly : r.destinationHelp}</p>
      {errors.destination_mode?.message ? <p className="text-sm font-semibold text-danger-700">{errors.destination_mode.message}</p> : null}
      <div className="flex flex-wrap gap-2">
        {(requiredSite ? (["registered"] as const) : (["registered", "written"] as const)).map((value) => (
          <label key={value} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-slate-400 bg-white px-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50">
            <input type="radio" value={value} className="h-5 w-5 accent-brand-700" {...register("destination_mode", { required: t.errors.field.chooseOne })} />
            {value === "registered" ? r.inSystem : r.notInSystem}
          </label>
        ))}
      </div>
      {mode === "registered" ? (
        <Field label={r.destinationSite} error={errors.destination_location_id?.message}>
          {({ id, describedBy, invalid }) => (
            <select id={id} aria-describedby={describedBy} aria-invalid={invalid || undefined} className={inputClass} {...register("destination_location_id", { validate: (value) => form.getValues("destination_mode") !== "registered" || Boolean(value) || t.errors.field.chooseOne })}>
              <option value="">{t.app.choose}</option>
              {(facilities.data?.items ?? [])
                .filter((site) => site.is_active)
                .map((site) => (
                  <option key={site.id} value={site.id}>
                    {site.name}
                  </option>
                ))}
            </select>
          )}
        </Field>
      ) : null}
      {mode === "written" ? (
        <Field label={r.destinationName} error={errors.destination_name_as_recorded?.message} noHiv>
          {({ id, describedBy, invalid }) => (
            <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={200} {...register("destination_name_as_recorded", { validate: (value) => form.getValues("destination_mode") !== "written" || Boolean(value.trim()) || t.errors.field.required })} />
          )}
        </Field>
      ) : null}
    </fieldset>
  );
}

function Reasons({ form, reasonSet }: { form: UseFormReturn<TransferValues>; reasonSet: string | null }) {
  const choices = useReferenceSet(reasonSet ?? "");
  const { register, watch, control, formState } = form;
  const codes = watch("reason_codes");
  const needsText = reasonSet === null || codes.includes(OTHER_REASON);
  return (
    <div className="flex flex-col gap-3">
      {reasonSet ? (
        <Controller
          control={control}
          name="reason_codes"
          render={({ field }) => <CheckList name="reason_codes" legend={r.reasons} choices={choices.data ?? []} value={field.value} onChange={field.onChange} />}
        />
      ) : null}
      {needsText ? (
        <Field label={reasonSet === null ? r.reasonWritten : r.otherReason} error={formState.errors.other_reason_as_recorded?.message} noHiv>
          {({ id, describedBy, invalid }) => (
            <TextArea id={id} describedBy={describedBy} invalid={invalid} maxLength={500} {...register("other_reason_as_recorded", { validate: (value) => !needsText || Boolean(value.trim()) || t.errors.field.required })} />
          )}
        </Field>
      ) : null}
    </div>
  );
}

export function TransferForm({
  movement,
  reasonSet,
  initial,
  visits,
  status,
  submitLabel,
  state,
  error,
  nothingChanged,
  beforeSave,
  aside,
  onSubmit,
  onCancel,
  allowLeave,
  errorExtra,
}: {
  movement: Movement;
  reasonSet: string | null;
  initial: TransferValues;
  visits?: Visit[];
  status?: TransferSlip["status"];
  submitLabel: string;
  state: SaveState;
  error: ApiError | null;
  nothingChanged?: boolean;
  beforeSave?: string;
  aside?: ReactNode;
  onSubmit: (values: TransferValues) => void;
  onCancel: () => void;
  allowLeave?: ReturnType<typeof useLeaveAllowed>;
  errorExtra?: ReactNode;
}) {
  const form = useForm<TransferValues>({ defaultValues: initial, mode: "onBlur" });
  const { register, handleSubmit, watch, setFocus, formState } = form;
  const values = watch() as unknown as Record<string, string | undefined>;
  const errors = formState.errors as Record<string, { message?: string } | undefined>;
  const showRefusal = movement === "refusal" || status === "refused";
  const showCancel = status === "cancelled";
  const showOutcome = status !== undefined && ["arrived", "not_arrived", "died_in_transit", "cancelled"].includes(status);
  const specs = [DATE_SPEC, ...CONDITION_SPECS, ...TEXT_SPECS, ...(showCancel ? [CANCEL_REASON_SPEC] : []), ...(showOutcome ? [OUTCOME_DATE_SPEC] : [])];
  const summary = [
    ...(errors.destination_mode?.message ? [{ name: "destination_mode", message: `${r.destination}: ${errors.destination_mode.message}` }] : []),
    ...(errors.destination_location_id?.message ? [{ name: "destination_location_id", message: `${r.destinationSite}: ${errors.destination_location_id.message}` }] : []),
    ...(errors.destination_name_as_recorded?.message ? [{ name: "destination_name_as_recorded", message: `${r.destinationName}: ${errors.destination_name_as_recorded.message}` }] : []),
    ...(errors.other_reason_as_recorded?.message ? [{ name: "other_reason_as_recorded", message: `${r.otherReason}: ${errors.other_reason_as_recorded.message}` }] : []),
    ...summaryFor(specs, errors),
  ];
  return (
    <>
      <UnsavedChanges when={formState.isDirty} allowed={allowLeave} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <form
          noValidate
          className="flex flex-col gap-4 lg:col-span-2"
          onSubmit={handleSubmit((formValues) => {
            if (state === "saving") return;
            onSubmit(formValues);
          })}
        >
          <ErrorSummary
            items={summary}
            onSelect={(name) => {
              if (name === "destination_mode") document.querySelector<HTMLInputElement>("#field-destination_mode input")?.focus();
              else setFocus(name as Path<TransferValues>);
            }}
          />
          {error ? (
            <div className="flex flex-col gap-2">
              <ServerError error={error} />
              {errorExtra}
            </div>
          ) : null}
          {nothingChanged ? <Alert tone="info" title={t.correction.nothingChanged} role="status" focus /> : null}
          <Section title={r.sectionTransfer}>
            <div className="flex flex-col gap-4">
              <SpecField spec={DATE_SPEC} register={register} errors={formState.errors} values={values} />
              <Destination form={form} requiredSite={movement === "to_otp" || movement === "return_to_otp"} />
              <Reasons form={form} reasonSet={reasonSet} />
              {showRefusal ? <SpecField spec={REFUSAL_SPEC} register={register} errors={formState.errors} values={values} /> : null}
              {visits && visits.length > 0 ? (
                <Field label={r.visit} optional>
                  {({ id }) => (
                    <SelectInput
                      id={id}
                      blankLabel={t.app.none}
                      choices={[...visits].reverse().map((visit) => ({ code: visit.id, label: `${formatDate(visit.visit_date)}${visit.visit_number ? ` · ${t.otp.visitNumber} ${visit.visit_number}` : ""}` }))}
                      {...register("follow_up_visit_id")}
                    />
                  )}
                </Field>
              ) : null}
            </div>
          </Section>
          <Section title={r.sectionCondition}>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {CONDITION_SPECS.map((spec) => (
                <SpecField key={spec.name} spec={spec} register={register} errors={formState.errors} values={values} />
              ))}
            </div>
          </Section>
          <Section title={r.sectionTreatment}>
            <div className="flex flex-col gap-4">
              {TEXT_SPECS.map((spec) => (
                <SpecField key={spec.name} spec={spec} register={register} errors={formState.errors} values={values} />
              ))}
            </div>
          </Section>
          {showCancel || showOutcome ? (
            <Section title={r.sectionOutcome}>
              <div className="flex flex-col gap-4">
                {showOutcome ? <SpecField spec={OUTCOME_DATE_SPEC} register={register} errors={formState.errors} values={values} /> : null}
                {showCancel ? <SpecField spec={CANCEL_REASON_SPEC} register={register} errors={formState.errors} values={values} /> : null}
              </div>
            </Section>
          ) : null}
          {beforeSave ? <Alert tone="attention" title={beforeSave} /> : null}
          <SaveBar>
            <SaveButton state={state} label={submitLabel} />
            <Button onClick={onCancel}>{t.app.cancel}</Button>
          </SaveBar>
        </form>
        {aside ? <div className="flex flex-col gap-4">{aside}</div> : null}
      </div>
    </>
  );
}
