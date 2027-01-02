import { forwardRef, useCallback, useId, useLayoutEffect, useRef, type InputHTMLAttributes, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { inputClass } from "./Field";
import { t } from "../text/en";
import { formatDateLong } from "../lib/dates";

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

/**
 * A date field with the chosen date read back in words under it ("Tuesday 5 January 2027"), so a
 * device set to another date format cannot mislead. The words are the field's description. They are
 * read from the field itself, because most forms set its value without React (register, reset).
 */
export const DateInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & Base>(
  function DateInput({ describedBy, invalid, className = "", id, onChange, ...props }, ref) {
    const fieldRef = useRef<HTMLInputElement | null>(null);
    const wordsRef = useRef<HTMLParagraphElement | null>(null);
    const fallbackId = useId();
    const wordsId = `${id ?? fallbackId}-in-words`;
    const readBack = useCallback(() => {
      if (wordsRef.current) wordsRef.current.textContent = formatDateLong(fieldRef.current?.value);
    }, []);
    // After every render: a reset or a new value from the parent shows at once.
    useLayoutEffect(readBack);
    const setRef = useCallback(
      (node: HTMLInputElement | null) => {
        fieldRef.current = node;
        if (typeof ref === "function") ref(node);
        else if (ref) ref.current = node;
      },
      [ref],
    );
    return (
      <>
        <input
          ref={setRef}
          id={id}
          type="date"
          aria-describedby={[describedBy, wordsId].filter(Boolean).join(" ")}
          aria-invalid={invalid || undefined}
          className={`${inputClass} max-w-52 ${className}`}
          {...props}
          onChange={(event) => {
            readBack();
            onChange?.(event);
          }}
        />
        <p id={wordsId} ref={wordsRef} className="text-sm text-slate-700" />
      </>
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
