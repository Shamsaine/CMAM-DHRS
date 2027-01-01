// Field specs: one description per form field drives the input, the conversion to the request,
// and the reading of a saved record back into the form (for corrections).
// A blank stays blank: it is sent as null, never as 0, "no" or "normal".
import type { FieldErrors, FieldValues, Path, UseFormRegister } from "react-hook-form";
import { Field } from "../../components/Field";
import { DateInput, NumberInput, SelectInput, TextArea, TextInput } from "../../components/inputs";
import { TriStateField } from "../../components/TriState";
import { DataList } from "../../components/Layout";
import { formatDate, utcToday } from "../../lib/dates";
import { displayDecimal } from "../../lib/decimals";
import { choice, decimal, fromTriState, integer, muac, text, triState, type TriState } from "../../lib/forms";
import { t } from "../../text/en";
import { decimalReading, muacReading, rules } from "./formRules";
import { useReferenceSet } from "./reference";

export type FieldKind = "tri" | "choice" | "integer" | "decimal" | "muac" | "text" | "longtext" | "date" | "wfhStandard";

export interface FieldSpec {
  /** The request key, also the form value name. */
  name: string;
  kind: FieldKind;
  label: string;
  /** Reference set for a choice. */
  set?: string;
  unit?: string;
  /** Decimal places allowed. */
  places?: number;
  maxLength?: number;
  hint?: string;
  /** Free text that others can read: "Do not write HIV information here." */
  noHiv?: boolean;
  required?: boolean;
  /** Where the saved record keeps the value, when it differs from name (choices: name without _code). */
  recordKey?: string;
}

export type FormValues = Record<string, string>;

export function emptyValues(specs: FieldSpec[]): FormValues {
  return Object.fromEntries(specs.map((spec) => [spec.name, spec.kind === "date" && spec.required ? utcToday() : ""]));
}

export function toRequestValue(spec: FieldSpec, value: string | undefined): unknown {
  switch (spec.kind) {
    case "tri":
      return triState(value as TriState);
    case "choice":
      return choice(value);
    case "wfhStandard":
      return choice(value);
    case "integer":
      return integer(value);
    case "decimal":
      return decimal(value, spec.places ?? 2);
    case "muac":
      return muac(value);
    case "date":
      return value ? value : null;
    default:
      return text(value);
  }
}

export function toRequest(specs: FieldSpec[], values: FormValues): Record<string, unknown> {
  return Object.fromEntries(specs.map((spec) => [spec.name, toRequestValue(spec, values[spec.name])]));
}

function recordKey(spec: FieldSpec): string {
  if (spec.recordKey) return spec.recordKey;
  if (spec.kind === "choice" && spec.name.endsWith("_code")) return spec.name.slice(0, -5);
  return spec.name;
}

/** A saved value back into the form: the code of a choice, Yes/No/Not recorded, digits as text. */
export function fromRecordValue(spec: FieldSpec, value: unknown): string {
  if (value === null || value === undefined) return "";
  switch (spec.kind) {
    case "tri":
      return fromTriState(value as boolean | null);
    case "choice":
      return typeof value === "object" ? ((value as { code?: string }).code ?? "") : String(value);
    case "decimal":
      return displayDecimal(String(value));
    default:
      return String(value);
  }
}

export function fromRecord(specs: FieldSpec[], record: Record<string, unknown>): FormValues {
  return Object.fromEntries(specs.map((spec) => [spec.name, fromRecordValue(spec, record[recordKey(spec)])]));
}

export function validateFor(spec: FieldSpec) {
  switch (spec.kind) {
    case "integer":
      return (value: string) => (spec.required && !value.trim() ? t.errors.field.required : rules.integer(value));
    case "decimal":
      return rules.decimal(spec.places ?? 2);
    case "muac":
      return rules.muac;
    case "date":
      return rules.pastDate(Boolean(spec.required));
    case "choice":
      return (value: string) => !spec.required || Boolean(value) || t.errors.field.chooseOne;
    case "text":
    case "longtext":
      return (value: string) => !spec.required || Boolean(value.trim()) || t.errors.field.required;
    default:
      return () => true;
  }
}

const WFH_STANDARDS = () => [
  { code: "who_z_score", label: t.admission.wfhStandards.who_z_score as string },
  { code: "nchs_percent_median", label: t.admission.wfhStandards.nchs_percent_median as string },
];

function ChoiceInput({ spec, id, describedBy, invalid, register }: { spec: FieldSpec; id: string; describedBy?: string; invalid: boolean; register: ReturnType<UseFormRegister<FieldValues>> }) {
  const set = useReferenceSet(spec.set ?? "");
  return <SelectInput id={id} describedBy={describedBy} invalid={invalid} choices={set.data ?? []} blankLabel={spec.required ? t.app.choose : t.app.notRecorded} {...register} />;
}

/** One field from its spec. */
export function SpecField<V extends FieldValues>({
  spec,
  register,
  errors,
  values,
  disabled,
}: {
  spec: FieldSpec;
  register: UseFormRegister<V>;
  errors: FieldErrors<V>;
  values: Record<string, string | undefined>;
  disabled?: boolean;
}) {
  const name = spec.name as Path<V>;
  const message = (errors as Record<string, { message?: string } | undefined>)[spec.name]?.message;
  const registration = register(name, { validate: validateFor(spec) as never, disabled });
  if (spec.kind === "tri") {
    return <TriStateField label={spec.label} hint={spec.hint} error={message} registration={registration} />;
  }
  const value = values[spec.name] ?? "";
  const reading = spec.kind === "decimal" ? decimalReading(value, spec.places ?? 2) : spec.kind === "muac" ? muacReading(value) : undefined;
  return (
    <div id={`field-${spec.name}`}>
      <Field label={spec.label} unit={spec.kind === "muac" ? "mm" : spec.unit} optional={!spec.required} hint={spec.hint} error={message} reading={reading} noHiv={spec.noHiv}>
        {({ id, describedBy, invalid }) => {
          switch (spec.kind) {
            case "choice":
              return <ChoiceInput spec={spec} id={id} describedBy={describedBy} invalid={invalid} register={registration as never} />;
            case "wfhStandard":
              return <SelectInput id={id} describedBy={describedBy} invalid={invalid} choices={WFH_STANDARDS()} {...registration} />;
            case "integer":
            case "muac":
              return <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...registration} />;
            case "decimal":
              return <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...registration} />;
            case "date":
              return <DateInput id={id} max={utcToday()} describedBy={describedBy} invalid={invalid} {...registration} />;
            case "longtext":
              return <TextArea id={id} describedBy={describedBy} invalid={invalid} maxLength={spec.maxLength} {...registration} />;
            default:
              return <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={spec.maxLength} autoComplete="off" {...registration} />;
          }
        }}
      </Field>
    </div>
  );
}

/** A grid of fields; yes/no fields take the full width. */
export function SpecFields<V extends FieldValues>({
  specs,
  register,
  errors,
  values,
}: {
  specs: FieldSpec[];
  register: UseFormRegister<V>;
  errors: FieldErrors<V>;
  values: Record<string, string | undefined>;
}) {
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {specs.map((spec) => (
        <div key={spec.name} className={spec.kind === "tri" || spec.kind === "longtext" ? "md:col-span-2" : ""}>
          <SpecField spec={spec} register={register} errors={errors} values={values} />
        </div>
      ))}
    </div>
  );
}

/** A saved value as text for reading: labels for choices, units beside numbers. Blank is "". */
export function displaySpecValue(spec: FieldSpec, record: Record<string, unknown>): string {
  const value = record[recordKey(spec)];
  if (value === null || value === undefined || value === "") return "";
  switch (spec.kind) {
    case "tri":
      return value === true ? t.app.yes : value === false ? t.app.no : "";
    case "choice":
      return typeof value === "object" ? ((value as { label?: string }).label ?? "") : String(value);
    case "wfhStandard":
      return t.admission.wfhStandards[String(value)] ?? String(value);
    case "decimal":
      return `${displayDecimal(String(value))}${spec.unit ? ` ${spec.unit}` : ""}`;
    case "muac":
      return `${String(value)} mm`;
    case "date":
      return formatDate(String(value));
    case "integer":
      return `${String(value)}${spec.unit ? ` ${spec.unit}` : ""}`;
    default:
      return String(value);
  }
}

/** A saved record read through its specs. */
export function SpecView({ specs, record }: { specs: FieldSpec[]; record: Record<string, unknown> }) {
  return <DataList items={specs.map((spec) => ({ term: spec.label, value: displaySpecValue(spec, record) }))} />;
}

/** Error summary items for the specs that have an error. */
export function summaryFor(specs: FieldSpec[], errors: Record<string, { message?: string } | undefined>) {
  return specs.filter((spec) => errors[spec.name]?.message).map((spec) => ({ name: spec.name, message: `${spec.label}: ${errors[spec.name]?.message}` }));
}

/** Labels of the specs by request key, for conflict reviews. */
export function labelsOf(specs: FieldSpec[]): Record<string, string> {
  return Object.fromEntries(specs.map((spec) => [spec.name, spec.label]));
}

/** Display a saved request value for a spec (conflict review). Choices show their label. */
export function describeSpecValue(spec: FieldSpec | undefined, value: unknown, labels: Record<string, string> = {}): string {
  if (value === null || value === undefined || value === "") return t.app.notRecorded;
  if (value === true) return t.app.yes;
  if (value === false) return t.app.no;
  if (Array.isArray(value)) return value.length ? value.map((item) => labels[String(item)] ?? String(item)).join(", ") : t.app.none;
  if (spec?.kind === "muac") return `${String(value)} mm`;
  if (spec?.kind === "choice" || spec?.kind === "wfhStandard") return labels[String(value)] ?? String(value);
  if (spec?.unit) return `${String(value)} ${spec.unit}`;
  return String(value);
}
