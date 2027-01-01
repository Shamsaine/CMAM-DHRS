// The frame of a form built from field specs: error summary, server error, sections, save bar,
// and the warning before unsaved work is left. Used by create and correct pages alike.
import type { ReactNode, RefObject } from "react";
import { useForm, type UseFormReturn } from "react-hook-form";
import type { ApiError } from "../../api/errors";
import type { SaveState } from "../../api/saveState";
import { Button, SaveButton } from "../../components/Button";
import { ErrorSummary } from "../../components/ErrorSummary";
import { Alert, ServerError } from "../../components/Feedback";
import { SaveBar, Section } from "../../components/Layout";
import { UnsavedChanges } from "../../components/UnsavedChanges";
import { t } from "../../text/en";
import { SpecFields, summaryFor, type FieldSpec, type FormValues } from "./fields";

export interface SpecSection {
  title?: string;
  specs: FieldSpec[];
  intro?: ReactNode;
}

export function SpecForm({
  sections,
  extraSpecs = [],
  initial,
  submitLabel,
  state,
  error,
  nothingChanged = false,
  onSubmit,
  onCancel,
  allowLeave,
  before,
  after,
  errorExtra,
}: {
  sections: SpecSection[];
  /** Specs rendered by before/after (for the error summary). */
  extraSpecs?: FieldSpec[];
  initial: FormValues;
  submitLabel: string;
  state: SaveState;
  error: ApiError | null;
  nothingChanged?: boolean;
  onSubmit: (values: FormValues) => void;
  onCancel: () => void;
  allowLeave?: RefObject<boolean>;
  before?: (form: UseFormReturn<FormValues>) => ReactNode;
  after?: (form: UseFormReturn<FormValues>) => ReactNode;
  errorExtra?: ReactNode;
}) {
  const form = useForm<FormValues>({ defaultValues: initial, mode: "onBlur" });
  const { register, handleSubmit, watch, setFocus, formState } = form;
  const values = watch();
  const specs = [...sections.flatMap((section) => section.specs), ...extraSpecs];
  const summary = summaryFor(specs, formState.errors as Record<string, { message?: string } | undefined>);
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
        {error ? (
          <div className="flex flex-col gap-2">
            <ServerError error={error} />
            {errorExtra}
          </div>
        ) : null}
        {nothingChanged ? <Alert tone="info" title={t.correction.nothingChanged} role="status" focus /> : null}
        {before?.(form)}
        {sections.map((section, index) => (
          <Section key={section.title ?? index} title={section.title}>
            {section.intro ? <div className="mb-3 text-slate-800">{section.intro}</div> : null}
            <SpecFields specs={section.specs} register={register} errors={formState.errors} values={values} />
          </Section>
        ))}
        {after?.(form)}
        <SaveBar>
          <SaveButton state={state} label={submitLabel} />
          <Button onClick={onCancel}>{t.app.cancel}</Button>
        </SaveBar>
      </form>
    </>
  );
}
