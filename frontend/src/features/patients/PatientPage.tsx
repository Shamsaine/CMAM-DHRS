import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { LinkButton } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { DataList, PageHeader, Section } from "../../components/Layout";
import { formatDate } from "../../lib/dates";
import { t } from "../../text/en";
import { useAccess } from "../shared/access";
import { admissionsHistory, fullName, getPatient, listCaregivers, listEpisodes, type HistoryItem } from "./api";
import { CaregiversSection } from "./Caregivers";
import { Episodes } from "./Episodes";

interface Event {
  date: string;
  label: string;
  to?: string;
}

/** A timeline built only from records the API returned. */
function timeline(registeredOn: string, history: HistoryItem[]): Event[] {
  const events: Event[] = [{ date: registeredOn.slice(0, 10), label: t.patient.registered }];
  for (const item of history) {
    events.push({ date: item.admission_date, label: t.patient.admitted, to: `/app/otp/${item.otp_admission_id}` });
    for (const transfer of item.transfers_out) {
      events.push({ date: transfer.transfer_date, label: t.patient.transferred(transfer.to_component_code.replace(/_/g, " ")), to: `/app/transfers/${transfer.transfer_id}` });
    }
    if (item.exit) events.push({ date: item.exit.exit_date, label: t.patient.exited(item.exit.exit_category.label) });
  }
  return events.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));
}

/** PAT-04 */
export function PatientPage() {
  const { patientId = "" } = useParams();
  const access = useAccess();
  const patient = useQuery({ queryKey: ["patients", patientId], queryFn: () => getPatient(patientId) });
  const history = useQuery({ queryKey: ["patients", patientId, "history"], queryFn: () => admissionsHistory(patientId) });
  const caregivers = useQuery({ queryKey: ["patients", patientId, "caregivers"], queryFn: () => listCaregivers(patientId) });
  const episodes = useQuery({ queryKey: ["patients", patientId, "episodes"], queryFn: () => listEpisodes(patientId) });

  if (patient.isPending) return <LoadingState />;
  if (patient.isError) return <ErrorState error={patient.error} onRetry={() => void patient.refetch()} />;
  const child = patient.data;
  const items = [...(history.data?.items ?? [])].sort((a, b) => (a.admission_date < b.admission_date ? 1 : -1));
  const active = items.find((item) => item.enrollment_status === "active");

  const mainAction = active ? (
    <LinkButton to={`/app/otp/${active.otp_admission_id}`} variant="primary">
      {t.patient.openOtp}
    </LinkButton>
  ) : history.data && access.can("otp.admissions.create") ? (
    <LinkButton to={`/app/patients/${patientId}/admissions/new`} variant="primary">
      {t.patient.admit}
    </LinkButton>
  ) : null;

  return (
    <>
      <PageHeader title={t.titles.patient} actions={mainAction}>
        <p className="mt-1 text-xl font-semibold">{fullName(child)}</p>
      </PageHeader>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Section
          title={t.patient.identity}
          actions={access.can("patients.update") ? <LinkButton to={`/app/patients/${patientId}/edit`}>{t.patient.edit}</LinkButton> : null}
        >
          <DataList
            items={[
              { term: t.patients.sex, value: child.sex?.label ?? "" },
              { term: t.patients.dateOfBirth, value: formatDate(child.date_of_birth) },
              { term: t.patients.site, value: child.registration_location.name },
            ]}
          />
        </Section>
        <Section title={t.patient.caregivers}>
          {caregivers.isPending ? <LoadingState /> : null}
          {caregivers.isError ? <ErrorState error={caregivers.error} onRetry={() => void caregivers.refetch()} /> : null}
          {caregivers.data ? <CaregiversSection patientId={patientId} links={caregivers.data} /> : null}
        </Section>
        <Section title={t.patient.history}>
          {history.isPending ? <LoadingState /> : null}
          {history.isError ? <ErrorState error={history.error} onRetry={() => void history.refetch()} /> : null}
          {history.data && items.length === 0 ? <EmptyState>{t.patient.noHistory}</EmptyState> : null}
          {items.length > 0 ? (
            <ul className="flex flex-col gap-2">
              {items.map((item) => (
                <li key={item.otp_admission_id} className="rounded-lg border border-slate-200 p-3">
                  <Link to={`/app/otp/${item.otp_admission_id}`} className="font-semibold text-brand-800 underline">
                    {t.otp.admitted} {formatDate(item.admission_date)}
                  </Link>
                  <span className="ml-2 rounded-full border border-slate-400 px-2 text-sm">{t.patient.status[item.enrollment_status]}</span>
                  <DataList
                    items={[
                      { term: t.patient.entry, value: [item.entry_category?.label, item.entry_subtype?.label].filter(Boolean).join(" – ") },
                      { term: t.patient.exit, value: item.exit ? `${item.exit.exit_category.label}, ${formatDate(item.exit.exit_date)}` : "" },
                      { term: t.patient.transferIn, value: item.transfer_in ? formatDate(item.transfer_in.transfer_date) : "" },
                      { term: t.patient.transfersOut, value: item.transfers_out.map((transfer) => formatDate(transfer.transfer_date)).join(", ") },
                    ]}
                  />
                </li>
              ))}
            </ul>
          ) : null}
        </Section>
        <Section title={t.patient.episodes}>
          {episodes.isPending ? <LoadingState /> : null}
          {episodes.isError ? <ErrorState error={episodes.error} onRetry={() => void episodes.refetch()} /> : null}
          {episodes.data ? <Episodes patientId={patientId} episodes={episodes.data} /> : null}
        </Section>
        <Section title={t.patient.timeline}>
          <ol className="flex flex-col gap-1">
            {timeline(child.created_at, items).map((event, index) => (
              <li key={index} className="flex gap-3">
                <span className="w-28 shrink-0 text-slate-700">{formatDate(event.date)}</span>
                {event.to ? (
                  <Link to={event.to} className="text-brand-800 underline">
                    {event.label}
                  </Link>
                ) : (
                  <span>{event.label}</span>
                )}
              </li>
            ))}
          </ol>
        </Section>
      </div>
    </>
  );
}
