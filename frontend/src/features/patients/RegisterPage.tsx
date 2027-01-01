import { useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { useFacilities } from "../../app/AppLayout";
import { Button, LinkButton, SaveButton } from "../../components/Button";
import { saveState } from "../../api/saveState";
import { ErrorSummary, type SummaryItem } from "../../components/ErrorSummary";
import { Alert, ServerError } from "../../components/Feedback";
import { Field, inputClass } from "../../components/Field";
import { applyServerIssues, bodyPath } from "../../components/formErrors";
import { DateInput, SelectInput, TextArea, TextInput } from "../../components/inputs";
import { DataList, PageHeader, SaveBar, Section } from "../../components/Layout";
import { UnsavedChanges } from "../../components/UnsavedChanges";
import { formatDate, isAfterUtcToday, isIsoDate, utcToday } from "../../lib/dates";
import { text } from "../../lib/forms";
import { t } from "../../text/en";
import { useReferenceSet } from "../shared/reference";
import { useWorkingSite } from "../shared/workingSite";
import { fullName, registerPatient, type DuplicateResult, type PatientCreate, type PatientDetail } from "./api";

export interface RegisterValues {
  registration_location_id: string;
  first_name: string;
  middle_name: string;
  last_name: string;
  sex_code: string;
  date_of_birth: string;
  caregiver: { first_name: string; middle_name: string; last_name: string; phone_number: string };
}

export const emptyRegister = (siteId: string | null): RegisterValues => ({
  registration_location_id: siteId ?? "",
  first_name: "",
  middle_name: "",
  last_name: "",
  sex_code: "",
  date_of_birth: "",
  caregiver: { first_name: "", middle_name: "", last_name: "", phone_number: "" },
});

/** Form values -> request. A caregiver is sent only when a name was given. */
export function toPatientCreate(values: RegisterValues, review?: { note: string }): PatientCreate {
  const caregiverFirst = text(values.caregiver.first_name);
  const caregiverLast = text(values.caregiver.last_name);
  const body: PatientCreate = {
    registration_location_id: values.registration_location_id,
    first_name: values.first_name.trim(),
    middle_name: text(values.middle_name),
    last_name: values.last_name.trim(),
    sex_code: text(values.sex_code),
    date_of_birth: text(values.date_of_birth),
    primary_caregiver:
      caregiverFirst && caregiverLast
        ? {
            first_name: caregiverFirst,
            middle_name: text(values.caregiver.middle_name),
            last_name: caregiverLast,
            phone_number: text(values.caregiver.phone_number),
          }
        : null,
    duplicate_review_confirmed: false,
  };
  // Confirmed only by a deliberate review; false is also the server's default.
  body.duplicate_review_confirmed = Boolean(review);
  if (review) body.duplicate_review_note = text(review.note);
  return body;
}

function DuplicateReview({
  values,
  result,
  sexLabel,
  saving,
  onDifferent,
  error,
}: {
  values: RegisterValues;
  result: DuplicateResult;
  sexLabel: string;
  saving: boolean;
  onDifferent: (note: string) => void;
  error: ApiError | null;
}) {
  const [confirming, setConfirming] = useState(false);
  const [checked, setChecked] = useState(false);
  const [note, setNote] = useState("");
  return (
    <Section title={t.register.duplicateHeading} id="duplicates">
      <Alert tone="attention" title={t.register.duplicateIntro} focus role="alert" />
      <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-2">
        <article className="rounded-lg border-2 border-info-700 bg-info-50 p-3">
          <h3 className="font-bold text-info-800">{t.register.newChild}</h3>
          <DataList
            items={[
              { term: t.patients.name, value: fullName(values) },
              { term: t.patients.sex, value: sexLabel },
              { term: t.patients.dateOfBirth, value: formatDate(values.date_of_birth) },
              { term: t.register.caregiver, value: [values.caregiver.first_name, values.caregiver.last_name].filter(Boolean).join(" ") },
              { term: t.register.phone, value: values.caregiver.phone_number },
            ]}
          />
        </article>
        {result.candidates.map((candidate) => (
          <article key={candidate.patient.id} className="rounded-lg border border-slate-300 bg-white p-3">
            <p className="text-sm font-semibold uppercase text-slate-700">
              {candidate.match_level === "strong" ? t.register.strong : t.register.possible}
            </p>
            <h3 className="font-bold">{fullName(candidate.patient)}</h3>
            <DataList
              items={[
                { term: t.patients.sex, value: candidate.patient.sex?.label ?? "" },
                { term: t.patients.dateOfBirth, value: formatDate(candidate.patient.date_of_birth) },
                { term: t.patients.site, value: candidate.patient.registration_location.name },
              ]}
            />
            <p className="mt-2 text-sm font-semibold">{t.register.reasons}</p>
            <ul className="list-disc pl-6 text-sm">
              {candidate.reasons.map((reason) => (
                <li key={reason}>{t.register.reasonText[reason] ?? reason}</li>
              ))}
            </ul>
            <LinkButton to={`/app/patients/${candidate.patient.id}`} className="mt-3 w-full sm:w-auto">
              {t.register.sameChild}
            </LinkButton>
          </article>
        ))}
      </div>
      {result.has_more ? <p className="mt-3 text-slate-800">{t.register.moreCandidates}</p> : null}
      <div className="mt-4 border-t border-slate-200 pt-4">
        {!confirming ? (
          <Button onClick={() => setConfirming(true)}>{t.register.differentChild}</Button>
        ) : (
          <form
            className="flex flex-col gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (checked && !saving) onDifferent(note);
            }}
          >
            <h3 className="font-bold">{t.register.confirmHeading}</h3>
            {error ? <ServerError error={error} /> : null}
            <label className="flex min-h-11 items-start gap-3">
              <input type="checkbox" className="mt-0.5 h-5 w-5 accent-brand-700" checked={checked} onChange={(event) => setChecked(event.target.checked)} />
              {t.register.confirmCheck}
            </label>
            <Field label={t.register.confirmNote} optional noHiv>
              {({ id, describedBy }) => <TextArea id={id} describedBy={describedBy} maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />}
            </Field>
            <div className="flex gap-2">
              <Button type="submit" variant="primary" disabled={!checked || saving}>
                {saving ? t.app.saving : t.register.confirmSubmit}
              </Button>
              <Button onClick={() => setConfirming(false)}>{t.app.cancel}</Button>
            </div>
          </form>
        )}
      </div>
    </Section>
  );
}

/** PAT-02 with the duplicate review (PAT-03). */
export function RegisterPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { siteId } = useWorkingSite();
  const facilities = useFacilities();
  const sexes = useReferenceSet("sex");
  const [duplicates, setDuplicates] = useState<DuplicateResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState<PatientDetail | null>(null);
  const form = useForm<RegisterValues>({ defaultValues: emptyRegister(siteId) });
  const { register, handleSubmit, getValues, setFocus, setError: setFieldError, watch, formState } = form;
  const values = watch();

  // Changing the details after a review means the review no longer applies.
  useEffect(() => {
    const subscription = watch(() => setDuplicates(null));
    return () => subscription.unsubscribe();
  }, [watch]);

  const mutation = useMutation({
    mutationFn: registerPatient,
    onSuccess: async (patient) => {
      setSaved(patient);
      setDuplicates(null);
      await queryClient.invalidateQueries({ queryKey: ["patients"] });
    },
    onError: (caught) => {
      const apiError = asApiError(caught);
      if (apiError.code === "PATIENT_DUPLICATE_REVIEW_REQUIRED") {
        setError(null);
        setDuplicates(apiError.details as unknown as DuplicateResult);
        return;
      }
      if (apiError.kind === "invalid") applyServerIssues(apiError, setFieldError, bodyPath<RegisterValues>);
      setError(apiError);
    },
  });

  const submit = handleSubmit((formValues) => {
    if (mutation.isPending) return;
    setError(null);
    mutation.mutate(toPatientCreate(formValues));
  });

  const summary: SummaryItem[] = Object.entries({
    registration_location_id: formState.errors.registration_location_id,
    first_name: formState.errors.first_name,
    last_name: formState.errors.last_name,
    date_of_birth: formState.errors.date_of_birth,
    "caregiver.first_name": formState.errors.caregiver?.first_name,
    "caregiver.last_name": formState.errors.caregiver?.last_name,
  })
    .filter(([, value]) => value?.message)
    .map(([name, value]) => ({ name, message: `${labelFor(name)}: ${value?.message}` }));

  if (saved) {
    return (
      <>
        <PageHeader title={t.register.savedHeading} />
        <Alert tone="success" title={`${t.app.saved}: ${fullName(saved)}`} focus role="status" />
        <div className="mt-4 flex flex-wrap gap-2">
          <LinkButton to={`/app/patients/${saved.id}/admissions/new`} variant="primary">
            {t.register.admit}
          </LinkButton>
          <LinkButton to={`/app/patients/${saved.id}`}>{t.register.openRecord}</LinkButton>
        </div>
      </>
    );
  }

  const sexLabel = sexes.data?.find((sex) => sex.code === values.sex_code)?.label ?? "";
  const maxDate = utcToday();

  return (
    <>
      <UnsavedChanges when={formState.isDirty && !mutation.isSuccess} />
      <PageHeader title={t.register.heading} />
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <ErrorSummary items={summary} onSelect={(name) => setFocus(name as Parameters<typeof setFocus>[0])} />
        {error ? <ServerError error={error} /> : null}
        <Section title={t.register.child}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label={t.register.site} error={formState.errors.registration_location_id?.message}>
              {({ id, describedBy, invalid }) => (
                <select id={id} aria-describedby={describedBy} aria-invalid={invalid || undefined} className={inputClass} {...register("registration_location_id", { required: t.errors.field.chooseOne })}>
                  <option value="">{t.app.choose}</option>
                  {(facilities.data?.items ?? []).filter((site) => site.is_active).map((site) => (
                    <option key={site.id} value={site.id}>
                      {site.name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <div />
            <Field label={t.register.firstName} error={formState.errors.first_name?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={100} autoComplete="off" {...register("first_name", { validate: (v) => v.trim() !== "" || t.errors.field.required })} />
              )}
            </Field>
            <Field label={t.register.middleName} optional>
              {({ id }) => <TextInput id={id} maxLength={100} autoComplete="off" {...register("middle_name")} />}
            </Field>
            <Field label={t.register.lastName} error={formState.errors.last_name?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={100} autoComplete="off" {...register("last_name", { validate: (v) => v.trim() !== "" || t.errors.field.required })} />
              )}
            </Field>
            <Field label={t.register.sex} optional>
              {({ id }) => <SelectInput id={id} choices={sexes.data ?? []} {...register("sex_code")} />}
            </Field>
            <Field label={t.register.dateOfBirth} optional hint={t.register.dobHelp} error={formState.errors.date_of_birth?.message}>
              {({ id, describedBy, invalid }) => (
                <DateInput
                  id={id}
                  max={maxDate}
                  describedBy={describedBy}
                  invalid={invalid}
                  {...register("date_of_birth", {
                    validate: (v) => !v || (isIsoDate(v) ? !isAfterUtcToday(v) || t.errors.field.futureDate : t.errors.field.date),
                  })}
                />
              )}
            </Field>
          </div>
        </Section>
        <Section title={t.register.caregiver}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label={t.register.caregiverFirst} optional error={formState.errors.caregiver?.first_name?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={100} autoComplete="off" {...register("caregiver.first_name", { validate: caregiverName })} />
              )}
            </Field>
            <Field label={t.register.caregiverMiddle} optional>
              {({ id }) => <TextInput id={id} maxLength={100} autoComplete="off" {...register("caregiver.middle_name")} />}
            </Field>
            <Field label={t.register.caregiverLast} optional error={formState.errors.caregiver?.last_name?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput id={id} describedBy={describedBy} invalid={invalid} maxLength={100} autoComplete="off" {...register("caregiver.last_name", { validate: caregiverName })} />
              )}
            </Field>
            <Field label={t.register.phone} optional>
              {({ id }) => <TextInput id={id} type="tel" inputMode="tel" maxLength={40} autoComplete="off" {...register("caregiver.phone_number")} />}
            </Field>
          </div>
        </Section>
        {!duplicates ? (
          <SaveBar>
            <SaveButton state={saveState(mutation)} label={t.register.submit} />
            <Button onClick={() => navigate(-1)}>{t.app.cancel}</Button>
          </SaveBar>
        ) : null}
      </form>
      {duplicates ? (
        <div className="mt-4">
          <DuplicateReview
            values={getValues()}
            result={duplicates}
            sexLabel={sexLabel}
            saving={mutation.isPending}
            error={error}
            onDifferent={(note) => {
              if (mutation.isPending) return;
              setError(null);
              mutation.mutate(toPatientCreate(getValues(), { note }));
            }}
          />
          <p className="mt-3">
            <Link to="/app/patients" className="text-brand-800 underline">
              {t.app.back}
            </Link>
          </p>
        </div>
      ) : null}
    </>
  );
}

/** A caregiver is optional, but when any of its fields is filled, both names are needed. */
function caregiverName(value: string, all: RegisterValues): true | string {
  const caregiver = all.caregiver;
  const anyFilled = [caregiver.first_name, caregiver.middle_name, caregiver.last_name, caregiver.phone_number].some((v) => v.trim() !== "");
  return !anyFilled || value.trim() !== "" || t.errors.field.required;
}

function labelFor(name: string): string {
  switch (name) {
    case "registration_location_id":
      return t.register.site;
    case "first_name":
      return t.register.firstName;
    case "last_name":
      return t.register.lastName;
    case "date_of_birth":
      return t.register.dateOfBirth;
    case "caregiver.first_name":
      return t.register.caregiverFirst;
    case "caregiver.last_name":
      return t.register.caregiverLast;
    default:
      return name;
  }
}
