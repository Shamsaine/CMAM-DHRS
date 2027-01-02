import { useId } from "react";
import type { ReferenceValue } from "./reference";
import { t } from "../../text/en";

/** Several choices from the reference data. Nothing is ticked for the user. */
export function CheckList({
  legend,
  choices,
  value,
  onChange,
  error,
  hint,
  name,
}: {
  legend: string;
  choices: ReferenceValue[];
  value: string[];
  onChange: (next: string[]) => void;
  error?: string;
  hint?: string;
  name: string;
}) {
  const id = useId();
  return (
    <fieldset id={`field-${name}`} tabIndex={-1} className="flex flex-col gap-1" aria-describedby={hint ? `${id}-hint` : undefined}>
      <legend className="font-semibold text-slate-900">{legend}</legend>
      {hint ? (
        <p id={`${id}-hint`} className="text-sm text-slate-700">
          {hint}
        </p>
      ) : null}
      {error ? <p className="text-sm font-semibold text-danger-700">{error}</p> : null}
      {choices.length === 0 ? <p className="text-slate-700">{t.app.loading}</p> : null}
      <div className="flex flex-col gap-1">
        {choices.map((choice) => (
          <label key={choice.code} className="flex min-h-11 cursor-pointer items-start gap-3 py-1">
            {/* The name is the label only; the guideline's source text is its description. */}
            <input
              type="checkbox"
              className="mt-0.5 h-5 w-5 shrink-0 accent-brand-700"
              aria-labelledby={`${id}-${choice.code}-label`}
              aria-describedby={choice.description ? `${id}-${choice.code}-description` : undefined}
              checked={value.includes(choice.code)}
              onChange={(event) => onChange(event.target.checked ? [...value, choice.code] : value.filter((code) => code !== choice.code))}
            />
            <span>
              <span id={`${id}-${choice.code}-label`}>{choice.label}</span>
              {choice.description ? (
                <span id={`${id}-${choice.code}-description`} className="block text-sm text-slate-700">
                  {choice.description}
                </span>
              ) : null}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
