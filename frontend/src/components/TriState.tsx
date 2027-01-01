import { useId } from "react";
import type { UseFormRegisterReturn } from "react-hook-form";
import { t } from "../text/en";

/** A Yes/No field the API allows to be null: three visible states, "Not recorded" by default. */
export function TriStateField({
  label,
  registration,
  error,
  hint,
}: {
  label: string;
  registration: UseFormRegisterReturn;
  error?: string;
  hint?: string;
}) {
  const id = useId();
  const options: { value: "yes" | "no" | ""; label: string }[] = [
    { value: "yes", label: t.forms.triState.yes },
    { value: "no", label: t.forms.triState.no },
    { value: "", label: t.forms.triState.unknown },
  ];
  return (
    <fieldset className="flex flex-col gap-1" aria-describedby={hint ? `${id}-hint` : undefined}>
      <legend className="font-semibold text-slate-900">{label}</legend>
      {hint ? (
        <p id={`${id}-hint`} className="text-sm text-slate-700">
          {hint}
        </p>
      ) : null}
      {error ? <p className="text-sm font-semibold text-danger-700">{error}</p> : null}
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value || "unknown"}
            className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-slate-400 bg-white px-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50 has-[:checked]:font-semibold"
          >
            <input type="radio" value={option.value} className="h-5 w-5 accent-brand-700" {...registration} />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Only for fields the API defines as plain true/false. */
export function CheckboxField({ label, registration, hint }: { label: string; registration: UseFormRegisterReturn; hint?: string }) {
  return (
    <label className="flex min-h-11 cursor-pointer items-start gap-3 py-2">
      <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0 accent-brand-700" {...registration} />
      <span>
        <span className="font-semibold">{label}</span>
        {hint ? <span className="block text-sm text-slate-700">{hint}</span> : null}
      </span>
    </label>
  );
}
