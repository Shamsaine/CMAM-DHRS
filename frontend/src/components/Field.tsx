import { useId, type ReactNode } from "react";
import { t } from "../text/en";

export interface FieldProps {
  label: string;
  hint?: ReactNode;
  error?: string;
  unit?: string;
  optional?: boolean;
  /** Shown under the field: what the value is read as (for example "= 11.4 cm"). */
  reading?: ReactNode;
  noHiv?: boolean;
  children: (ids: { id: string; describedBy: string | undefined; invalid: boolean }) => ReactNode;
}

export function Field({ label, hint, error, unit, optional, reading, noHiv, children }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const readingId = `${id}-reading`;
  const hivId = `${id}-hiv`;
  const describedBy =
    [hint ? hintId : null, error ? errorId : null, reading ? readingId : null, noHiv ? hivId : null]
      .filter(Boolean)
      .join(" ") || undefined;
  return (
    <div className="flex flex-col gap-1" data-field={id}>
      <label htmlFor={id} className="font-semibold text-slate-900">
        {label}
        {unit ? <span className="font-normal text-slate-700"> ({unit})</span> : null}
        {optional ? <span className="font-normal text-slate-600"> – {t.app.optional}</span> : null}
      </label>
      {hint ? (
        <p id={hintId} className="text-sm text-slate-700">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="text-sm font-semibold text-danger-700">
          <span aria-hidden="true">✕ </span>
          {error}
        </p>
      ) : null}
      <div className="flex items-center gap-2">
        {children({ id, describedBy, invalid: Boolean(error) })}
        {unit ? <span className="shrink-0 text-slate-700" aria-hidden="true">{unit}</span> : null}
      </div>
      {reading ? (
        <p id={readingId} className="text-sm text-info-800">
          {reading}
        </p>
      ) : null}
      {noHiv ? (
        <p id={hivId} className="text-sm text-slate-700">
          {t.app.noHiv}
        </p>
      ) : null}
    </div>
  );
}

export const inputClass =
  "min-h-11 w-full rounded-lg border border-slate-500 bg-white px-3 py-2 text-base text-slate-900 " +
  "aria-[invalid=true]:border-danger-700 aria-[invalid=true]:border-2 disabled:bg-slate-100";
