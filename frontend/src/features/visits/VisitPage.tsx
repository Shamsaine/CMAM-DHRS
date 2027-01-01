import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { LinkButton } from "../../components/Button";
import { ErrorState, LoadingState } from "../../components/Feedback";
import { DataList, PageHeader, Section } from "../../components/Layout";
import { formatDate, formatTimestamp } from "../../lib/dates";
import { displayDecimal, mmToCm } from "../../lib/decimals";
import { t } from "../../text/en";
import { getVisit } from "../otp/api";
import { useAccess } from "../shared/access";
import { fullName } from "../patients/api";

function yesNo(value: boolean | null): string {
  if (value === true) return t.app.yes;
  if (value === false) return t.app.no;
  return "";
}

function withUnit(value: string | number | null, unit: string): string {
  if (value === null || value === "") return "";
  return `${typeof value === "string" ? displayDecimal(value) : value} ${unit}`;
}

/** VIS-02: the visit as recorded, with "Correct" for those allowed. */
export function VisitPage() {
  const { admissionId = "", visitId = "" } = useParams();
  const query = useQuery({ queryKey: ["otp", admissionId, "visit", visitId], queryFn: () => getVisit(visitId) });
  const access = useAccess();
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const visit = query.data;
  return (
    <>
      <PageHeader
        title={t.titles.visit}
        actions={
          <>
            {access.can("otp.visits.correct") ? (
              <LinkButton to={`/app/otp/${admissionId}/visits/${visitId}/correct`}>{t.visit.correct}</LinkButton>
            ) : null}
            <LinkButton to={`/app/otp/${admissionId}`}>{t.app.back}</LinkButton>
          </>
        }
      >
        <p className="text-lg text-slate-800">{fullName(visit.admission.patient)}</p>
        <p className="text-slate-700">
          {formatDate(visit.visit_date)}
          {visit.visit_number ? ` · ${t.otp.visitNumber} ${visit.visit_number}` : ""}
        </p>
      </PageHeader>
      <div className="flex flex-col gap-4">
        <Section title={t.visit.measurements}>
          <DataList
            items={[
              { term: t.admission.weight, value: withUnit(visit.weight_kg, "kg") },
              { term: t.admission.height, value: withUnit(visit.height_length_cm, "cm") },
              { term: t.admission.muac, value: visit.muac_mm !== null ? `${visit.muac_mm} mm = ${mmToCm(visit.muac_mm)} cm` : "" },
              { term: t.admission.oedema, value: visit.bilateral_pitting_oedema?.label ?? "" },
              { term: t.admission.wfh, value: visit.wfh_value ? `${displayDecimal(visit.wfh_value)}${visit.wfh_reference_standard ? ` (${t.admission.wfhStandards[visit.wfh_reference_standard]})` : ""}` : "" },
              { term: t.visit.weightLoss, value: yesNo(visit.weight_loss) },
              { term: t.visit.noWeightChange, value: yesNo(visit.no_weight_change) },
            ]}
          />
        </Section>
        <Section title={t.visit.symptoms}>
          <DataList
            items={[
              { term: t.visit.diarrhoea, value: withUnit(visit.diarrhoea_days, t.visit.days) },
              { term: t.visit.vomiting, value: withUnit(visit.vomiting_days, t.visit.days) },
              { term: t.visit.fever, value: withUnit(visit.fever_days, t.visit.days) },
              { term: t.visit.cough, value: withUnit(visit.cough_days, t.visit.days) },
            ]}
          />
        </Section>
        <Section title={t.visit.examination}>
          <DataList
            items={[
              { term: t.visit.temperature, value: withUnit(visit.temperature_c, t.visit.temperatureUnit) },
              { term: t.visit.respiratoryRate, value: withUnit(visit.respiratory_rate_per_min, t.visit.respiratoryRateUnit) },
              { term: t.visit.dehydrated, value: yesNo(visit.dehydrated) },
              { term: t.visit.pallor, value: yesNo(visit.palmar_pallor_anaemia) },
              { term: t.visit.infection, value: yesNo(visit.superficial_infection) },
            ]}
          />
        </Section>
        <Section title={t.visit.action}>
          <DataList
            items={[
              { term: t.visit.rutfTest, value: visit.rutf_test?.label ?? "" },
              { term: t.visit.medicationRequired, value: yesNo(visit.action_medication_required) },
              { term: t.visit.medicationDetails, value: visit.action_medication_details ?? "" },
              { term: t.visit.sachets, value: withUnit(visit.rutf_sachets_dispensed, t.visit.sachetsUnit) },
              { term: t.visit.examiner, value: visit.examiner_name ?? "" },
              { term: t.visit.outcome, value: visit.visit_outcome?.label ?? "" },
            ]}
          />
          <p className="mt-3 text-xs text-slate-600">{formatTimestamp(visit.updated_at)}</p>
        </Section>
      </div>
    </>
  );
}
