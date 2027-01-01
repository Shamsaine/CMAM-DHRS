import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { Button, LinkButton } from "../../components/Button";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { DataList, PageHeader, Section } from "../../components/Layout";
import { formatDate } from "../../lib/dates";
import { displayDecimal } from "../../lib/decimals";
import { clearFlash, peekFlash } from "../../lib/flash";
import { t } from "../../text/en";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { ChecksPanel } from "../warnings/ChecksPanel";
import { AbsenceDialog } from "./AbsenceDialog";
import { getAdmission, getAttendance, listAllVisits, type AdmissionAny, type Visit } from "./api";
import { Progress } from "./Progress";

export function otpKeys(admissionId: string) {
  return {
    admission: ["otp", admissionId, "admission"] as const,
    visits: ["otp", admissionId, "visits"] as const,
    attendance: ["otp", admissionId, "attendance"] as const,
  };
}

export function useAdmission(admissionId: string) {
  return useQuery({ queryKey: otpKeys(admissionId).admission, queryFn: () => getAdmission(admissionId) });
}

export function useVisits(admissionId: string) {
  return useQuery({ queryKey: otpKeys(admissionId).visits, queryFn: () => listAllVisits(admissionId) });
}

// After a visit whose outcome goes with another record, that page is offered (an empty form).
// Nothing is created automatically, and the exit form pre-selects no category.
const OUTCOME_PAGE: Record<string, { path: string; label: string }> = {
  recovered: { path: "exit", label: t.visit.openExit },
  non_recovered: { path: "exit", label: t.visit.openExit },
  died: { path: "exit", label: t.visit.openExit },
  defaulter: { path: "exit", label: t.visit.openExit },
  transferred_to_inpatient: { path: "transfers/new", label: t.visit.openTransfer },
  refused_inpatient_care: { path: "transfers/new", label: t.visit.openTransfer },
};

/** In OTP, transferred or exited, from what the record holds. */
export function careStatus(admission: AdmissionAny): "active" | "transferred" | "ended" {
  if (admission.component_enrollment.status === "active") return "active";
  if ("exit" in admission && admission.exit) return "ended";
  if ("transfers_out" in admission && admission.transfers_out.length > 0) return "transferred";
  return "ended";
}

function Attendance({ admissionId }: { admissionId: string }) {
  const query = useQuery({ queryKey: otpKeys(admissionId).attendance, queryFn: () => getAttendance(admissionId) });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const data = query.data;
  return (
    <div className="flex flex-col gap-1">
      <p>{t.otp.lastAttended(formatDate(data.last_attended_on))}</p>
      {data.days_since_last_attended !== null ? <p>{t.otp.daysSince(data.days_since_last_attended)}</p> : null}
      <p>{t.otp.absences(data.recorded_consecutive_absences)}</p>
      {data.last_recorded_absence_on ? <p>{t.otp.lastAbsence(formatDate(data.last_recorded_absence_on))}</p> : null}
      <p className="text-sm text-slate-700">{t.otp.unrecordedNote}</p>
    </div>
  );
}

function VisitList({ admissionId, visits }: { admissionId: string; visits: Visit[] }) {
  if (visits.length === 0) return <EmptyState>{t.otp.noVisits}</EmptyState>;
  return (
    <ul className="flex flex-col divide-y divide-slate-200">
      {[...visits].reverse().map((visit) => (
        <li key={visit.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <Link to={`/app/otp/${admissionId}/visits/${visit.id}`} className="font-semibold text-brand-800 underline">
            {formatDate(visit.visit_date)}
            {visit.visit_number ? ` · ${t.otp.visitNumber} ${visit.visit_number}` : ""}
          </Link>
          <span className="text-slate-800">
            {[visit.weight_kg ? `${displayDecimal(visit.weight_kg)} kg` : null, visit.muac_mm !== null ? `${visit.muac_mm} mm` : null, visit.visit_outcome?.label ?? null]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** OTP-01: the main page of the app. */
export function OtpRecordPage() {
  const { admissionId = "" } = useParams();
  const access = useAccess();
  const admission = useAdmission(admissionId);
  const visits = useVisits(admissionId);
  const [absenceOpen, setAbsenceOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [flash] = useState(() => peekFlash(admissionId));
  useEffect(() => clearFlash(flash), [flash]);

  if (admission.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  const record = admission.data;
  const status = careStatus(record);
  const active = status === "active";
  const child = record.patient;

  return (
    <>
      <PageHeader
        title={t.titles.otpRecord}
        actions={
          active && access.can("otp.visits.create") ? (
            <>
              <LinkButton to={`/app/otp/${admissionId}/visits/new`} variant="primary" className="text-lg">
                {t.otp.recordVisit}
              </LinkButton>
              <Button onClick={() => setAbsenceOpen(true)}>{t.otp.recordAbsence}</Button>
            </>
          ) : null
        }
      >
        <p className="mt-1 text-xl font-semibold">
          <Link to={`/app/patients/${child.id}`} className="text-brand-900 underline">
            {fullName(child)}
          </Link>
        </p>
        <p className="mt-1 inline-block rounded-full border border-slate-400 px-3 py-0.5 text-sm font-semibold">{t.otp.status[status]}</p>
      </PageHeader>
      {flash ? (
        <div className="mb-4">
          <Alert tone="success" title={t.visit.savedHeading} role="status" focus>
            {flash.outcomeCode && OUTCOME_PAGE[flash.outcomeCode] ? (
              <p>
                {t.visit.outcomeNext}{" "}
                <Link to={`/app/otp/${admissionId}/${OUTCOME_PAGE[flash.outcomeCode]?.path}`} className="font-semibold text-brand-800 underline">
                  {OUTCOME_PAGE[flash.outcomeCode]?.label}
                </Link>
              </p>
            ) : null}
          </Alert>
        </div>
      ) : null}
      {notice ? (
        <div className="mb-4">
          <Alert tone="success" title={notice} role="status" focus />
        </div>
      ) : null}
      {!active ? (
        <div className="mb-4">
          <Alert tone="neutral" title={t.otp.endedNote} />
        </div>
      ) : null}
      <div className="flex flex-col gap-4">
        <Section>
          <DataList
            items={[
              { term: t.patients.sex, value: child.sex?.label ?? "" },
              { term: t.patients.dateOfBirth, value: formatDate(child.date_of_birth) },
              { term: t.admission.ageMonths, value: record.age_months !== null ? t.otp.ageAtAdmission(record.age_months) : "" },
              { term: t.admission.registrationNumber, value: record.otp_registration_number ?? "" },
              { term: t.otp.site, value: record.component_enrollment.service_location.name },
              { term: t.admission.date, value: formatDate(record.admission_date) },
              { term: t.admission.entryCategory, value: [record.entry_category?.label, record.entry_subtype?.label].filter(Boolean).join(" – ") },
            ]}
          />
          {access.can("otp.admissions.correct") ? (
            <div className="mt-3">
              <LinkButton to={`/app/otp/${admissionId}/correct`}>{t.otp.correctAdmission}</LinkButton>
            </div>
          ) : null}
        </Section>
        <ChecksPanel admissionId={admissionId} />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <Section title={t.otp.progress}>
              {visits.isPending ? <LoadingState /> : null}
              {visits.isError ? <ErrorState error={visits.error} onRetry={() => void visits.refetch()} /> : null}
              {visits.data ? <Progress admission={record} visits={visits.data} /> : null}
            </Section>
          </div>
          <Section title={t.otp.attendance}>
            <Attendance admissionId={admissionId} />
          </Section>
        </div>
        <Section title={t.otp.visits}>{visits.data ? <VisitList admissionId={admissionId} visits={visits.data} /> : null}</Section>
        <Section title={t.otp.sections}>
          <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {[
              { to: "assessment", label: t.otp.assessment },
              { to: "treatments", label: t.otp.medicines },
              { to: "home-visits", label: t.otp.homeVisits },
              { to: "transfers", label: t.otp.transfers },
              { to: "exit", label: t.otp.exit },
            ].map((item) => (
              <li key={item.to}>
                <Link to={`/app/otp/${admissionId}/${item.to}`} className="flex min-h-11 items-center rounded-lg border border-slate-300 px-3 font-semibold text-brand-800 underline">
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
          {active ? (
            <div className="mt-4 flex flex-wrap gap-2">
              {access.can("otp.treatments.create") ? <LinkButton to={`/app/otp/${admissionId}/treatments/new`}>{t.otp.recordMedicine}</LinkButton> : null}
              {access.can("otp.home_visits.create") ? <LinkButton to={`/app/otp/${admissionId}/home-visits/new`}>{t.otp.requestHomeVisit}</LinkButton> : null}
              {access.can("transfers.create") ? <LinkButton to={`/app/otp/${admissionId}/transfers/new`}>{t.otp.transfer}</LinkButton> : null}
              {access.can("otp.exits.create") ? <LinkButton to={`/app/otp/${admissionId}/exit`}>{t.otp.recordExit}</LinkButton> : null}
            </div>
          ) : null}
        </Section>
      </div>
      <AbsenceDialog
        admissionId={admissionId}
        visits={visits.data ?? []}
        open={absenceOpen}
        onClose={() => setAbsenceOpen(false)}
        onSaved={() => {
          setAbsenceOpen(false);
          setNotice(t.absence.saved);
        }}
      />
    </>
  );
}
