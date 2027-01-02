// FUP-01: children in OTP, with attendance facts. Filters start empty: no number of absences is
// suggested. No "due" or "overdue": there is no visit calendar (O41).
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Link } from "react-router";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { useFacilities } from "../../app/AppLayout";
import { Button, LinkButton } from "../../components/Button";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { inputClass } from "../../components/Field";
import { DateInput } from "../../components/inputs";
import { PageHeader, Section } from "../../components/Layout";
import { formatDate, isIsoDate, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { AbsenceDialog } from "../otp/AbsenceDialog";
import { GuidancePanel } from "../otp/GuidancePanel";
import { useVisits } from "../otp/OtpRecordPage";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { useWorkingSite } from "../shared/workingSite";

type Filters = components["schemas"]["OtpFollowUpFilters"];
type Item = components["schemas"]["OtpFollowUpItem"];

const f = t.followUp;

export function listFollowUp(filters: Filters, page: number) {
  return unwrap(api.GET("/api/v1/otp/follow-up-list", { params: { query: { filters, page, page_size: 25 } } }));
}

function followUpGuidance() {
  return unwrap(api.GET("/api/v1/otp/guidance/follow-up"));
}

export interface FollowUpForm {
  site: string;
  minAbsences: string;
  lastAttendedBefore: string;
  openHomeVisit: "" | "yes" | "no";
}

/** The filter form -> the server's filters. Blank stays out: nothing is suggested. */
export function toFollowUpFilters(form: FollowUpForm): Filters {
  const min = form.minAbsences.trim();
  return {
    service_location_id: form.site || null,
    min_recorded_consecutive_absences: /^\d+$/.test(min) ? Number(min) : null,
    last_attended_before: isIsoDate(form.lastAttendedBefore) ? form.lastAttendedBefore : null,
    has_open_home_visit: form.openHomeVisit === "yes" ? true : form.openHomeVisit === "no" ? false : null,
  };
}

function RowAbsence({ admissionId, open, onClose, onSaved }: { admissionId: string; open: boolean; onClose: () => void; onSaved: () => void }) {
  const visits = useVisits(admissionId);
  return <AbsenceDialog admissionId={admissionId} visits={visits.data ?? []} open={open} onClose={onClose} onSaved={onSaved} />;
}

function Row({ item, onAbsence }: { item: Item; onAbsence: (id: string) => void }) {
  const access = useAccess();
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Link to={`/app/otp/${item.otp_admission_id}`} className="text-lg font-semibold text-brand-800 underline">
          {fullName(item.child)}
        </Link>
        <span className="text-sm text-slate-700">
          {item.service_location.name}
          {item.otp_registration_number ? ` · ${t.otp.registrationNumber} ${item.otp_registration_number}` : ""}
        </span>
      </div>
      <p className="text-slate-800">
        {t.otp.lastAttended(formatDate(item.last_attended_on))} {t.otp.daysSince(item.days_since_last_attended)} {t.otp.absences(item.recorded_consecutive_absences)}
      </p>
      {item.community_health_worker_name ? <p className="text-sm text-slate-700">{t.admission.chw}: {item.community_health_worker_name}</p> : null}
      <div className="flex flex-wrap gap-2">
        {access.can("otp.visits.create") ? <Button onClick={() => onAbsence(item.otp_admission_id)}>{t.otp.recordAbsence}</Button> : null}
        {item.home_visits_visible && item.open_home_visit_id ? (
          <LinkButton to={`/app/home-visits/${item.open_home_visit_id}`}>{f.openHomeVisit}</LinkButton>
        ) : item.home_visits_visible && access.can("otp.home_visits.create") ? (
          <LinkButton to={`/app/otp/${item.otp_admission_id}/home-visits/new`}>{t.otp.requestHomeVisit}</LinkButton>
        ) : null}
        <LinkButton to={`/app/otp/${item.otp_admission_id}`}>{f.openRecord}</LinkButton>
      </div>
    </li>
  );
}

/** FUP-01 */
export function FollowUpPage() {
  const id = useId();
  const { siteId } = useWorkingSite();
  const facilities = useFacilities();
  const guidance = useQuery({ queryKey: ["guidance", "follow-up"], queryFn: followUpGuidance, staleTime: Infinity });
  const [draft, setDraft] = useState<FollowUpForm>({ site: siteId ?? "", minAbsences: "", lastAttendedBefore: "", openHomeVisit: "" });
  const [applied, setApplied] = useState<FollowUpForm>(draft);
  const [page, setPage] = useState(1);
  const [absenceFor, setAbsenceFor] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const filters = toFollowUpFilters(applied);
  const query = useQuery({ queryKey: ["follow-up", filters, page], queryFn: () => listFollowUp(filters, page) });
  const pages = query.data ? Math.max(1, Math.ceil(query.data.total / 25)) : 1;
  const minInvalid = draft.minAbsences.trim() !== "" && !/^\d+$/.test(draft.minAbsences.trim());
  return (
    <>
      <PageHeader title={t.titles.followUp} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <Section title={f.filters}>
            <form
              className="grid grid-cols-1 gap-4 md:grid-cols-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (minInvalid) return;
                setApplied(draft);
                setPage(1);
              }}
            >
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-site`} className="font-semibold">
                  {f.site}
                </label>
                <select id={`${id}-site`} className={inputClass} value={draft.site} onChange={(event) => setDraft({ ...draft, site: event.target.value })}>
                  <option value="">{t.nav.allSites}</option>
                  {(facilities.data?.items ?? []).map((site) => (
                    <option key={site.id} value={site.id}>
                      {site.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-min`} className="font-semibold">
                  {f.minAbsences} <span className="font-normal text-slate-600">– {t.app.optional}</span>
                </label>
                {minInvalid ? <p className="text-sm font-semibold text-danger-700">{t.errors.field.wholeNumber}</p> : null}
                <input id={`${id}-min`} type="text" inputMode="numeric" autoComplete="off" aria-invalid={minInvalid || undefined} className={`${inputClass} max-w-40`} value={draft.minAbsences} onChange={(event) => setDraft({ ...draft, minAbsences: event.target.value })} />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-before`} className="font-semibold">
                  {f.lastAttendedBefore} <span className="font-normal text-slate-600">– {t.app.optional}</span>
                </label>
                <DateInput id={`${id}-before`} max={utcToday()} value={draft.lastAttendedBefore} onChange={(event) => setDraft({ ...draft, lastAttendedBefore: event.target.value })} />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-hv`} className="font-semibold">
                  {f.openHomeVisitFilter}
                </label>
                <select id={`${id}-hv`} className={inputClass} value={draft.openHomeVisit} onChange={(event) => setDraft({ ...draft, openHomeVisit: event.target.value as FollowUpForm["openHomeVisit"] })}>
                  <option value="">{f.any}</option>
                  <option value="yes">{t.app.yes}</option>
                  <option value="no">{t.app.no}</option>
                </select>
              </div>
              <div className="md:col-span-2">
                <Button type="submit" variant="primary">
                  {f.apply}
                </Button>
              </div>
            </form>
          </Section>
          {notice ? <Alert tone="success" title={notice} role="status" focus /> : null}
          <Section>
            {query.isPending ? <LoadingState /> : null}
            {query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : null}
            {query.data ? (
              <>
                <p className="text-sm text-slate-700">{t.app.total(query.data.total)}</p>
                <p className="text-sm text-slate-700">{t.otp.unrecordedNote}</p>
                {query.data.items.length === 0 ? (
                  <div className="mt-2">
                    <EmptyState>{f.none}</EmptyState>
                  </div>
                ) : (
                  <ul className="divide-y divide-slate-200">
                    {query.data.items.map((item) => (
                      <Row key={item.otp_admission_id} item={item} onAbsence={(admission) => { setNotice(null); setAbsenceFor(admission); }} />
                    ))}
                  </ul>
                )}
                {pages > 1 ? (
                  <div className="mt-3 flex items-center gap-2">
                    <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>
                      {t.app.previous}
                    </Button>
                    <span>{t.app.page(page, pages)}</span>
                    <Button disabled={page >= pages} onClick={() => setPage(page + 1)}>
                      {t.app.next}
                    </Button>
                  </div>
                ) : null}
              </>
            ) : null}
          </Section>
        </div>
        <GuidancePanel title={f.guidance} query={guidance} />
      </div>
      {absenceFor ? (
        <RowAbsence
          admissionId={absenceFor}
          open
          onClose={() => setAbsenceFor(null)}
          onSaved={() => {
            setAbsenceFor(null);
            setNotice(t.absence.saved);
            void query.refetch();
          }}
        />
      ) : null}
    </>
  );
}
