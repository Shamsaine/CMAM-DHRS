import { forwardRef, type InputHTMLAttributes, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { inputClass } from "./Field";
import { t } from "../text/en";

type Base = { describedBy?: string; invalid?: boolean };

export const TextInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & Base>(
  function TextInput({ describedBy, invalid, className = "", ...props }, ref) {
    return (
      <input
        ref={ref}
        type="text"
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        className={`${inputClass} ${className}`}
        {...props}
      />
    );
  },
);

/** A number typed as text: the number keypad opens, and the value never changes on scroll. */
export const NumberInput = forwardRef<
  HTMLInputElement,
  InputHTMLAttributes<HTMLInputElement> & Base & { decimals?: boolean }
>(function NumberInput({ describedBy, invalid, decimals = false, className = "", ...props }, ref) {
  return (
    <input
      ref={ref}
      type="text"
      inputMode={decimals ? "decimal" : "numeric"}
      autoComplete="off"
      aria-describedby={describedBy}
      aria-invalid={invalid || undefined}
      className={`${inputClass} max-w-40 ${className}`}
      {...props}
    />
  );
});

export const DateInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & Base>(
  function DateInput({ describedBy, invalid, className = "", ...props }, ref) {
    return (
      <input
        ref={ref}
        type="date"
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        className={`${inputClass} max-w-52 ${className}`}
        {...props}
      />
    );
  },
);

export const TextArea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & Base>(
  function TextArea({ describedBy, invalid, className = "", ...props }, ref) {
    return (
      <textarea
        ref={ref}
        rows={3}
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        className={`${inputClass} ${className}`}
        {...props}
      />
    );
  },
);

export interface Choice {
  code: string;
  label: string;
  description?: string | null;
}

export const SelectInput = forwardRef<
  HTMLSelectElement,
  SelectHTMLAttributes<HTMLSelectElement> & Base & { choices: Choice[]; blankLabel?: string }
>(function SelectInput({ describedBy, invalid, choices, blankLabel = t.app.notRecorded, className = "", ...props }, ref) {
  return (
    <select
      ref={ref}
      aria-describedby={describedBy}
      aria-invalid={invalid || undefined}
      className={`${inputClass} ${className}`}
      {...props}
    >
      <option value="">{blankLabel}</option>
      {choices.map((choice) => (
        <option key={choice.code} value={choice.code}>
          {choice.label}
        </option>
      ))}
    </select>
  );
});
