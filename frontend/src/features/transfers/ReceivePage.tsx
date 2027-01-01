// TRF-02: receive a transferred child into OTP at the destination site. An admission form: the
// slip's registration number is offered, not copied. The entry type is left to the server.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { Button } from "../../components/Button";
import { ErrorState, LoadingState } from "../../components/Feedback";
import { DataList, PageHeader, Section } from "../../components/Layout";
import { CheckboxField } from "../../components/TriState";
import { useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { WfhBand } from "../otp/WfhBand";
import { fullName } from "../patients/api";
import { toRequest, type FieldSpec, type FormValues } from "../shared/fields";
import { SpecForm, type SpecSection } from "../shared/SpecForm";
import { getTransfer, receiveIntoOtp, type InboundAdmission } from "./api";

const ad = t.admission;

const SECTIONS: SpecSection[] = [
  {
    title: ad.sectionAdmission,
    specs: [
      { name: "admission_date", kind: "date", label: ad.date, required: true },
      { name: "otp_registration_number", kind: "text", label: ad.registrationNumber, maxLength: 100 },
      { name: "age_months", kind: "integer", label: ad.ageMonths, unit: ad.ageUnit },
      { name: "referral_source_code", kind: "choice", label: ad.referralSource, set: "ng_otp_referral_source" },
      { name: "distance_to_home_hours", kind: "decimal", places: 2, label: ad.distance, unit: ad.distanceUnit },
      { name: "community_health_worker_name", kind: "text", label: ad.chw, maxLength: 200 },
    ],
  },
  {
    title: ad.cardTicks,
    specs: [
      { name: "card_readmission", kind: "tri", label: ad.cardReadmission },
      { name: "card_relapse", kind: "tri", label: ad.cardRelapse },
      { name: "card_defaulter", kind: "tri", label: ad.cardDefaulter },
    ],
  },
  {
    title: ad.sectionMeasurements,
    specs: [
      { name: "weight_kg", kind: "decimal", places: 3, label: ad.weight, unit: "kg" },
      { name: "height_length_cm", kind: "decimal", places: 2, label: ad.height, unit: "cm" },
      { name: "muac_mm", kind: "muac", label: ad.muac },
      { name: "bilateral_pitting_oedema_code", kind: "choice", label: ad.oedema, set: "ng_otp_oedema_grade" },
      { name: "wfh_value", kind: "decimal", places: 3, label: ad.wfh },
      { name: "wfh_reference_standard", kind: "wfhStandard", label: ad.wfhStandard },
    ],
  },
];

const SPECS: FieldSpec[] = SECTIONS.flatMap((section) => section.specs);
const CRITERIA = ["admission_criterion_oedema", "admission_criterion_muac", "admission_criterion_wfh"] as const;

/** Form values -> request. The three criteria are plain true/false; the entry type is not sent. */
export function toInboundRequest(values: FormValues): InboundAdmission {
  const flags = values as unknown as Record<string, unknown>;
  return {
    ...(toRequest(SPECS, values) as Omit<InboundAdmission, "admission_criterion_oedema" | "admission_criterion_muac" | "admission_criterion_wfh">),
    admission_date: values.admission_date ?? "",
    admission_criterion_oedema: flags.admission_criterion_oedema === true,
    admission_criterion_muac: flags.admission_criterion_muac === true,
    admission_criterion_wfh: flags.admission_criterion_wfh === true,
    form_version: "ng_fmoh_2010_annex6_otp_card",
  };
}

export function ReceivePage() {
  const { transferId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const slip = useQuery({ queryKey: ["transfer", transferId], queryFn: () => getTransfer(transferId), staleTime: Infinity });
  const allowLeaveRef = useLeaveAllowed();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (body: InboundAdmission) => receiveIntoOtp(transferId, body),
    onSuccess: async (received) => {
      allowLeaveRef.current = true;
      queryClient.setQueryData(["transfer", transferId], received.transfer);
      await queryClient.invalidateQueries({ queryKey: ["transfers"] });
      await queryClient.invalidateQueries({ queryKey: ["home"] });
      await queryClient.invalidateQueries({ queryKey: ["patients"] });
      navigate(`/app/otp/${received.admission.id}`);
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  if (slip.isPending) return <LoadingState />;
  if (slip.isError) return <ErrorState error={slip.error} onRetry={() => void slip.refetch()} />;
  const data = slip.data;
  const initial: FormValues = { ...Object.fromEntries(SPECS.map((spec) => [spec.name, ""])), admission_date: utcToday() };
  return (
    <>
      <PageHeader title={t.titles.receive}>
        <p className="text-lg text-slate-800">{fullName(data.child)}</p>
      </PageHeader>
      <SpecForm
        sections={SECTIONS}
        initial={initial}
        submitLabel={t.transfer.receiveSubmit}
        state={saveState(mutation)}
        error={error}
        allowLeave={allowLeaveRef}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(toInboundRequest(values));
        }}
        onCancel={() => navigate(`/app/transfers/${transferId}`)}
        before={(form) => (
          <Section title={t.transfer.fromSlip}>
            <DataList
              items={[
                { term: t.transfer.from, value: data.origin.name },
                { term: t.transfer.to, value: data.destination?.name ?? "" },
                { term: t.transfer.date, value: formatDate(data.transfer_date) },
                { term: ad.registrationNumber, value: data.otp_registration_number ?? "" },
              ]}
            />
            <p className="mt-2 text-sm text-slate-700">{t.transfer.entryByServer}</p>
            {data.otp_registration_number ? (
              <Button className="mt-2" onClick={() => form.setValue("otp_registration_number", data.otp_registration_number ?? "", { shouldDirty: true })}>
                {t.transfer.useSlipNumber}
              </Button>
            ) : null}
          </Section>
        )}
        after={(form) => {
          const values = form.watch();
          return (
            <Section title={ad.criteria}>
              <div className="mb-3">
                <WfhBand sexCode={data.child.sex?.code} height={values.height_length_cm ?? ""} weight={values.weight_kg ?? ""} />
              </div>
              <p className="text-sm text-slate-700">{ad.criteriaHelp}</p>
              <CheckboxField label={ad.criterionOedema} registration={form.register(CRITERIA[0])} />
              <CheckboxField label={ad.criterionMuac} registration={form.register(CRITERIA[1])} />
              <CheckboxField label={ad.criterionWfh} registration={form.register(CRITERIA[2])} />
            </Section>
          );
        }}
      />
    </>
  );
}
