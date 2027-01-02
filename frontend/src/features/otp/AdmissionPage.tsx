import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useForm, type UseFormRegister } from "react-hook-form";
import { useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { useFacilities } from "../../app/AppLayout";
import { Button, LinkButton, SaveButton } from "../../components/Button";
import { saveState } from "../../api/saveState";
import { ErrorSummary, type SummaryItem } from "../../components/ErrorSummary";
import { Alert, ErrorState, LoadingState, ServerError } from "../../components/Feedback";
import { Field, inputClass } from "../../components/Field";
import { applyServerIssues, bodyPath } from "../../components/formErrors";
import { DateInput, NumberInput, SelectInput, TextInput } from "../../components/inputs";
import { DataList, PageHeader, SaveBar, Section } from "../../components/Layout";
import { CheckboxField, TriStateField } from "../../components/TriState";
import { UnsavedChanges } from "../../components/UnsavedChanges";
import { formatDate, utcToday } from "../../lib/dates";
import { displayDecimal } from "../../lib/decimals";
import { choice, decimal, integer, muac, text, triState, type TriState } from "../../lib/forms";
import { t } from "../../text/en";
import { admissionsHistory, fullName, getPatient, type HistoryItem } from "../patients/api";
import { decimalReading, muacReading, rules } from "../shared/formRules";
import { useReferenceSet } from "../shared/reference";
import { useWorkingSite } from "../shared/workingSite";
import { createAdmission, readmissionGuidance, type AdmissionCreate } from "./api";
import { GuidancePanel } from "./GuidancePanel";
import { WfhBand } from "./WfhBand";

export interface AdmissionValues {
  service_location_id: string;
  admission_date: string;
  otp_registration_number: string;
  age_months: string;
  referral_source_code: string;
  distance_to_home_hours: string;
  community_health_worker_name: string;
  entry_category_code: string;
  entry_subtype_code: string;
  card_readmission: TriState;
  card_relapse: TriState;
  card_defaulter: TriState;
  weight_kg: string;
  height_length_cm: string;
  muac_mm: string;
  bilateral_pitting_oedema_code: string;
  wfh_value: string;
  wfh_reference_standard: string;
  admission_criterion_oedema: boolean;
  admission_criterion_muac: boolean;
  admission_criterion_wfh: boolean;
  link_previous: boolean;
}

/** The label of a chosen reference value, or "" (shown as "Not recorded"). */
function label(choices: { code: string; label: string }[] | undefined, code: string): string {
  return code ? (choices?.find((item) => item.code === code)?.label ?? code) : "";
}

/** A three-state tick as written: Yes, No, or "" (shown as "Not recorded"). */
function tri(value: TriState): string {
  return value === "yes" ? t.app.yes : value === "no" ? t.app.no : "";
}

export function emptyAdmission(siteId: string | null): AdmissionValues {
  return {
    service_location_id: siteId ?? "",
    admission_date: utcToday(),
    otp_registration_number: "",
    age_months: "",
    referral_source_code: "",
    distance_to_home_hours: "",
    community_health_worker_name: "",
    entry_category_code: "",
    entry_subtype_code: "",
    card_readmission: "",
    card_relapse: "",
    card_defaulter: "",
    weight_kg: "",
    height_length_cm: "",
    muac_mm: "",
    bilateral_pitting_oedema_code: "",
    wfh_value: "",
    wfh_reference_standard: "",
    admission_criterion_oedema: false,
    admission_criterion_muac: false,
    admission_criterion_wfh: false,
    link_previous: false,
  };
}

/** Form values -> request. Blanks become null; nothing is derived or filled in. */
export function toAdmissionCreate(values: AdmissionValues, patientId: string, previousId: string | null): AdmissionCreate {
  return {
    form_version: "ng_fmoh_2010_annex6_otp_card",
    patient_id: patientId,
    service_location_id: values.service_location_id,
    admission_date: values.admission_date,
    otp_registration_number: text(values.otp_registration_number),
    age_months: integer(values.age_months),
    referral_source_code: choice(values.referral_source_code),
    distance_to_home_hours: decimal(values.distance_to_home_hours, 2),
    community_health_worker_name: text(values.community_health_worker_name),
    entry_category_code: choice(values.entry_category_code),
    entry_subtype_code: choice(values.entry_subtype_code),
    card_readmission: triState(values.card_readmission),
    card_relapse: triState(values.card_relapse),
    card_defaulter: triState(values.card_defaulter),
    weight_kg: decimal(values.weight_kg, 3),
    height_length_cm: decimal(values.height_length_cm, 2),
    muac_mm: muac(values.muac_mm),
    bilateral_pitting_oedema_code: choice(values.bilateral_pitting_oedema_code),
    wfh_value: decimal(values.wfh_value, 3),
    wfh_reference_standard: (choice(values.wfh_reference_standard) as AdmissionCreate["wfh_reference_standard"]) ?? null,
    admission_criterion_oedema: values.admission_criterion_oedema,
    admission_criterion_muac: values.admission_criterion_muac,
    admission_criterion_wfh: values.admission_criterion_wfh,
    previous_otp_admission_id: values.link_previous && previousId ? previousId : null,
  };
}

function EarlierAdmission({ item, register }: { item: HistoryItem; register: UseFormRegister<AdmissionValues> }) {
  const guidance = useQuery({ queryKey: ["guidance", "readmission"], queryFn: readmissionGuidance, staleTime: Infinity });
  return (
    <Section title={t.admission.previous}>
      <p className="text-slate-800">{t.admission.previousHelp}</p>
      <DataList
        items={[
          { term: t.otp.admitted, value: formatDate(item.admission_date) },
          { term: t.admission.entryCategory, value: item.entry_category?.label ?? "" },
          { term: t.patient.exit, value: item.exit ? `${item.exit.exit_category.label}, ${formatDate(item.exit.exit_date)}` : "" },
          { term: "", value: item.days_since_previous_exit !== null ? t.patient.daysSincePrevious(item.days_since_previous_exit) : "" },
        ].filter((entry) => entry.term !== "" || entry.value !== "")}
      />
      <CheckboxField label={t.admission.linkPrevious} registration={register("link_previous")} />
      <div className="mt-3">
        <GuidancePanel title={t.admission.readmissionGuidance} query={guidance} />
      </div>
    </Section>
  );
}

const STEPS = 4;
const STEP_OF: Partial<Record<keyof AdmissionValues, number>> = {
  service_location_id: 1,
  admission_date: 1,
  age_months: 1,
  distance_to_home_hours: 1,
  weight_kg: 3,
  height_length_cm: 3,
  muac_mm: 3,
  wfh_value: 3,
};

/** ADM-01 */
export function AdmissionPage() {
  const { patientId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { siteId } = useWorkingSite();
  const facilities = useFacilities();
  const patient = useQuery({ queryKey: ["patients", patientId], queryFn: () => getPatient(patientId) });
  const history = useQuery({ queryKey: ["patients", patientId, "history"], queryFn: () => admissionsHistory(patientId) });
  const referral = useReferenceSet("ng_otp_referral_source");
  const oedema = useReferenceSet("ng_otp_oedema_grade");
  const categories = useReferenceSet("ng_otp_entry_category");
  const subtypes = useReferenceSet("ng_otp_entry_subtype");
  const [step, setStep] = useState(1);
  const [error, setError] = useState<ApiError | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const form = useForm<AdmissionValues>({ defaultValues: emptyAdmission(siteId), mode: "onBlur" });
  const { register, handleSubmit, watch, setFocus, setError: setFieldError, formState } = form;
  const values = watch();

  const earlier = (history.data?.items ?? [])
    .filter((item) => item.exit)
    .sort((a, b) => (a.admission_date < b.admission_date ? 1 : -1))[0];
  const active = (history.data?.items ?? []).find((item) => item.enrollment_status === "active");

  const mutation = useMutation({
    mutationFn: createAdmission,
    onSuccess: async (admission) => {
      setSavedId(admission.id);
      await queryClient.invalidateQueries({ queryKey: ["patients", patientId] });
    },
    onError: (caught) => {
      const apiError = asApiError(caught);
      if (apiError.kind === "invalid") applyServerIssues(apiError, setFieldError, bodyPath<AdmissionValues>);
      setError(apiError);
      if (apiError.unconfirmed) void queryClient.invalidateQueries({ queryKey: ["patients", patientId] });
    },
  });

  const submit = handleSubmit(
    (formValues) => {
      if (mutation.isPending) return;
      setError(null);
      mutation.mutate(toAdmissionCreate(formValues, patientId, earlier?.otp_admission_id ?? null));
    },
    (invalid) => {
      const first = (Object.keys(invalid) as (keyof AdmissionValues)[]).map((name) => STEP_OF[name] ?? STEPS).sort()[0];
      setStep(first ?? STEPS);
    },
  );

  function goToField(name: string) {
    setStep(STEP_OF[name as keyof AdmissionValues] ?? STEPS);
    setTimeout(() => setFocus(name as keyof AdmissionValues), 0);
  }

  if (patient.isPending) return <LoadingState />;
  if (patient.isError) return <ErrorState error={patient.error} onRetry={() => void patient.refetch()} />;

  if (savedId) {
    return (
      <>
        <PageHeader title={t.admission.savedHeading} />
        <Alert tone="success" title={t.admission.savedHeading} focus role="status">
          <p>{t.admission.later}</p>
        </Alert>
        <div className="mt-4 flex flex-wrap gap-2">
          <LinkButton to={`/app/otp/${savedId}`} variant="primary">
            {t.admission.openRecord}
          </LinkButton>
          <LinkButton to={`/app/otp/${savedId}/assessment`}>{t.admission.nextAssessment}</LinkButton>
          <LinkButton to={`/app/otp/${savedId}/treatments`}>{t.admission.nextMedicines}</LinkButton>
        </div>
      </>
    );
  }

  const errors = formState.errors;
  const summary: SummaryItem[] = (
    [
      ["service_location_id", t.admission.site],
      ["admission_date", t.admission.date],
      ["age_months", t.admission.ageMonths],
      ["distance_to_home_hours", t.admission.distance],
      ["weight_kg", t.admission.weight],
      ["height_length_cm", t.admission.height],
      ["muac_mm", t.admission.muac],
      ["wfh_value", t.admission.wfh],
    ] as const
  )
    .filter(([name]) => errors[name]?.message)
    .map(([name, label]) => ({ name, message: `${label}: ${errors[name]?.message}` }));

  const show = (n: number) => (step === n ? "flex" : "hidden md:flex");
  const sexCode = patient.data.sex?.code;

  return (
    <>
      <UnsavedChanges when={formState.isDirty} />
      <PageHeader title={t.admission.heading}>
        <p className="text-lg text-slate-800">{fullName(patient.data)}</p>
      </PageHeader>
      <p className="mb-3 text-sm text-slate-700 md:hidden" aria-live="polite">
        {t.admission.stepOf(step, STEPS)}: {t.admission.steps[step - 1]}
      </p>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <ErrorSummary items={summary} onSelect={goToField} />
        {error ? (
          <div className="flex flex-col gap-2">
            <ServerError error={error} />
            {error.code === "CMAM_ACTIVE_ENROLLMENT_EXISTS" && active ? (
              <LinkButton to={`/app/otp/${active.otp_admission_id}`}>{t.admission.activeExists}</LinkButton>
            ) : null}
            {error.code === "OTP_TRANSFER_UNRESOLVED" ? <LinkButton to="/app/transfers">{t.admission.transferUnresolved}</LinkButton> : null}
          </div>
        ) : null}

        <div className={`${show(1)} flex-col gap-4`}>
          <Section title={t.admission.sectionAdmission}>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field label={t.admission.site} error={errors.service_location_id?.message}>
                {({ id, describedBy, invalid }) => (
                  <select id={id} aria-describedby={describedBy} aria-invalid={invalid || undefined} className={inputClass} {...register("service_location_id", { required: t.errors.field.chooseOne })}>
                    <option value="">{t.app.choose}</option>
                    {(facilities.data?.items ?? []).filter((site) => site.is_active).map((site) => (
                      <option key={site.id} value={site.id}>
                        {site.name}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label={t.admission.date} error={errors.admission_date?.message}>
                {({ id, describedBy, invalid }) => (
                  <DateInput id={id} max={utcToday()} describedBy={describedBy} invalid={invalid} {...register("admission_date", { validate: rules.pastDate(true) })} />
                )}
              </Field>
              <Field label={t.admission.registrationNumber} optional>
                {({ id }) => <TextInput id={id} maxLength={100} autoComplete="off" {...register("otp_registration_number")} />}
              </Field>
              <Field label={t.admission.ageMonths} unit={t.admission.ageUnit} optional error={errors.age_months?.message}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("age_months", { validate: rules.integer })} />}
              </Field>
              <Field label={t.admission.referralSource} optional>
                {({ id }) => <SelectInput id={id} choices={referral.data ?? []} {...register("referral_source_code")} />}
              </Field>
              <Field label={t.admission.distance} unit={t.admission.distanceUnit} optional error={errors.distance_to_home_hours?.message} reading={decimalReading(values.distance_to_home_hours, 2)}>
                {({ id, describedBy, invalid }) => (
                  <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("distance_to_home_hours", { validate: rules.decimal(2) })} />
                )}
              </Field>
              <Field label={t.admission.chw} optional>
                {({ id }) => <TextInput id={id} maxLength={200} autoComplete="off" {...register("community_health_worker_name")} />}
              </Field>
            </div>
          </Section>
          {earlier ? <EarlierAdmission item={earlier} register={register} /> : null}
        </div>

        <div className={`${show(2)} flex-col gap-4`}>
          <Section title={t.admission.sectionEntry}>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field label={t.admission.entryCategory} optional>
                {({ id }) => <SelectInput id={id} choices={categories.data ?? []} {...register("entry_category_code")} />}
              </Field>
              <Field label={t.admission.entrySubtype} optional hint={t.admission.entrySubtypeHelp}>
                {({ id, describedBy }) => <SelectInput id={id} describedBy={describedBy} choices={subtypes.data ?? []} {...register("entry_subtype_code")} />}
              </Field>
            </div>
            {values.entry_subtype_code ? (
              <p className="mt-2 text-sm text-slate-800">{subtypes.data?.find((item) => item.code === values.entry_subtype_code)?.description}</p>
            ) : null}
            <fieldset className="mt-4 flex flex-col gap-3">
              <legend className="font-semibold">{t.admission.cardTicks}</legend>
              <TriStateField label={t.admission.cardReadmission} registration={register("card_readmission")} />
              <TriStateField label={t.admission.cardRelapse} registration={register("card_relapse")} />
              <TriStateField label={t.admission.cardDefaulter} registration={register("card_defaulter")} />
            </fieldset>
          </Section>
        </div>

        <div className={`${show(3)} flex-col gap-4`}>
          <Section title={t.admission.sectionMeasurements}>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field label={t.admission.weight} unit="kg" optional error={errors.weight_kg?.message} reading={decimalReading(values.weight_kg, 3)}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("weight_kg", { validate: rules.decimal(3) })} />}
              </Field>
              <Field label={t.admission.height} unit="cm" optional error={errors.height_length_cm?.message} reading={decimalReading(values.height_length_cm, 2)}>
                {({ id, describedBy, invalid }) => (
                  <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("height_length_cm", { validate: rules.decimal(2) })} />
                )}
              </Field>
              <Field label={t.admission.muac} unit="mm" optional error={errors.muac_mm?.message} reading={muacReading(values.muac_mm)}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("muac_mm", { validate: rules.muac })} />}
              </Field>
              <Field label={t.admission.oedema} optional>
                {({ id }) => <SelectInput id={id} choices={oedema.data ?? []} {...register("bilateral_pitting_oedema_code")} />}
              </Field>
              <div className="md:col-span-2">
                <WfhBand sexCode={sexCode} height={values.height_length_cm} weight={values.weight_kg} />
              </div>
              <Field label={t.admission.wfh} optional error={errors.wfh_value?.message} reading={decimalReading(values.wfh_value, 3)}>
                {({ id, describedBy, invalid }) => <NumberInput id={id} decimals describedBy={describedBy} invalid={invalid} {...register("wfh_value", { validate: rules.decimal(3) })} />}
              </Field>
              <Field label={t.admission.wfhStandard} optional>
                {({ id }) => (
                  <SelectInput
                    id={id}
                    choices={[
                      { code: "who_z_score", label: t.admission.wfhStandards.who_z_score as string },
                      { code: "nchs_percent_median", label: t.admission.wfhStandards.nchs_percent_median as string },
                    ]}
                    {...register("wfh_reference_standard")}
                  />
                )}
              </Field>
            </div>
            <fieldset className="mt-4">
              <legend className="font-semibold">{t.admission.criteria}</legend>
              <p className="text-sm text-slate-700">{t.admission.criteriaHelp}</p>
              <CheckboxField label={t.admission.criterionOedema} registration={register("admission_criterion_oedema")} />
              <CheckboxField label={t.admission.criterionMuac} registration={register("admission_criterion_muac")} />
              <CheckboxField label={t.admission.criterionWfh} registration={register("admission_criterion_wfh")} />
            </fieldset>
          </Section>
        </div>

        <div className={`${show(4)} flex-col gap-4`}>
          <Section title={t.admission.sectionReview}>
            <p className="mb-3 text-slate-800">{t.admission.reviewIntro}</p>
            {/* Every value entered, grouped as on the card; blanks read "Not recorded". No HIV data. */}
            <div className="flex flex-col gap-5">
              <div>
                <h3 className="mb-2 font-bold">{t.admission.sectionAdmission}</h3>
                <DataList
                  items={[
                    { term: t.admission.site, value: facilities.data?.items.find((site) => site.id === values.service_location_id)?.name ?? "" },
                    { term: t.admission.date, value: formatDate(values.admission_date) },
                    { term: t.admission.registrationNumber, value: values.otp_registration_number.trim() },
                    { term: t.admission.ageMonths, value: values.age_months ? `${values.age_months} ${t.admission.ageUnit}` : "" },
                    { term: t.admission.referralSource, value: label(referral.data, values.referral_source_code) },
                    { term: t.admission.distance, value: values.distance_to_home_hours ? `${displayDecimal(values.distance_to_home_hours.replace(",", "."))} ${t.admission.distanceUnit}` : "" },
                    { term: t.admission.chw, value: values.community_health_worker_name.trim() },
                    ...(earlier ? [{ term: t.admission.previous, value: values.link_previous ? t.admission.linked : t.admission.notLinked }] : []),
                  ]}
                />
              </div>
              <div>
                <h3 className="mb-2 font-bold">{t.admission.sectionEntry}</h3>
                <DataList
                  items={[
                    { term: t.admission.entryCategory, value: label(categories.data, values.entry_category_code) },
                    { term: t.admission.entrySubtype, value: label(subtypes.data, values.entry_subtype_code) },
                    { term: t.admission.cardReadmission, value: tri(values.card_readmission) },
                    { term: t.admission.cardRelapse, value: tri(values.card_relapse) },
                    { term: t.admission.cardDefaulter, value: tri(values.card_defaulter) },
                  ]}
                />
              </div>
              <div>
                <h3 className="mb-2 font-bold">{t.admission.sectionMeasurements}</h3>
                <DataList
                  items={[
                    { term: t.admission.weight, value: values.weight_kg ? `${displayDecimal(values.weight_kg.replace(",", "."))} kg` : "" },
                    { term: t.admission.height, value: values.height_length_cm ? `${displayDecimal(values.height_length_cm.replace(",", "."))} cm` : "" },
                    { term: t.admission.muac, value: values.muac_mm ? `${values.muac_mm} mm` : "" },
                    { term: t.admission.oedema, value: label(oedema.data, values.bilateral_pitting_oedema_code) },
                    { term: t.admission.wfh, value: values.wfh_value ? displayDecimal(values.wfh_value.replace(",", ".")) : "" },
                    { term: t.admission.wfhStandard, value: values.wfh_reference_standard ? (t.admission.wfhStandards[values.wfh_reference_standard] ?? "") : "" },
                    { term: `${t.admission.criteria}: ${t.admission.criterionOedema}`, value: values.admission_criterion_oedema ? t.admission.ticked : t.admission.notTicked },
                    { term: `${t.admission.criteria}: ${t.admission.criterionMuac}`, value: values.admission_criterion_muac ? t.admission.ticked : t.admission.notTicked },
                    { term: `${t.admission.criteria}: ${t.admission.criterionWfh}`, value: values.admission_criterion_wfh ? t.admission.ticked : t.admission.notTicked },
                  ]}
                />
              </div>
            </div>
          </Section>
        </div>

        <SaveBar>
          <div className="flex w-full flex-wrap gap-2 md:hidden">
            {step > 1 ? <Button onClick={() => setStep(step - 1)}>{t.app.previous}</Button> : null}
            {step < STEPS ? (
              <Button variant="primary" onClick={() => setStep(step + 1)}>
                {t.app.next}
              </Button>
            ) : null}
          </div>
          <SaveButton state={saveState(mutation)} label={t.admission.submit} className={step === STEPS ? "" : "hidden md:inline-flex"} />
          <Button className="hidden md:inline-flex" onClick={() => navigate(`/app/patients/${patientId}`)}>
            {t.app.cancel}
          </Button>
        </SaveBar>
      </form>
    </>
  );
}
