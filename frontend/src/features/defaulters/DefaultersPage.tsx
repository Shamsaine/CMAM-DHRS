// DEF-01: children who left OTP as defaulters. Confirm the date the child was known to be alive,
// open the exit to record, correct or withdraw a death report. Death is written plainly.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useId, useState } from "react";
import { Link } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { useFacilities } from "../../app/AppLayout";
import { Button, LinkButton } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { inputClass } from "../../components/Field";
import { PageHeader, Section } from "../../components/Layout";
import { formatDate, isIsoDate, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { correctExit, getExitById, listDefaulters, type Defaulter, type DefaulterFilters } from "../exits/api";
import { refreshOtpRecord } from "../otp/refresh";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { isVersionConflict } from "../../lib/corrections";
import { SpecForm } from "../shared/SpecForm";
import { useWorkingSite } from "../shared/workingSite";

const df = t.defaulters;

export interface DefaulterForm {
  site: string;
  exitFrom: string;
  exitTo: string;
  confirmation: "" | "confirmed" | "unconfirmed";
  deathReported: "" | "yes" | "no";
}

export function toDefaulterFilters(form: DefaulterForm): DefaulterFilters {
  return {
    service_location_id: form.site || null,
    exit_date_from: isIsoDate(form.exitFrom) ? form.exitFrom : null,
    exit_date_to: isIsoDate(form.exitTo) ? form.exitTo : null,
    confirmation: form.confirmation || null,
    death_reported: form.deathReported === "yes" ? true : form.deathReported === "no" ? false : null,
  };
}

/** Correct only defaulter_confirmed_on, against the exit's exact version. */
export function ConfirmAliveDialog({ exitId, open, onClose, onSaved }: { exitId: string; open: boolean; onClose: () => void; onSaved: () => void }) {
  const queryClient = useQueryClient();
  const exit = useQuery({ queryKey: ["exit", exitId], queryFn: () => getExitById(exitId), enabled: open, staleTime: 0 });
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: async (date: string) => {
      const record = exit.data ?? (await getExitById(exitId));
      return correctExit(exitId, { defaulter_confirmed_on: date, expected_updated_at: record.updated_at });
    },
    onSuccess: async (saved) => {
      queryClient.setQueryData(["otp", saved.otp_admission_id, "exit"], saved);
      await refreshOtpRecord(queryClient, saved.otp_admission_id);
      await queryClient.invalidateQueries({ queryKey: ["defaulters"] });
      onSaved();
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (isVersionConflict(apiError)) await exit.refetch();
    },
  });
  return (
    <Dialog open={open} title={df.confirmHeading} onClose={onClose}>
      <p>{df.confirmIntro}</p>
      {exit.isPending ? <LoadingState /> : null}
      {exit.isError ? <ErrorState error={exit.error} onRetry={() => void exit.refetch()} /> : null}
      {exit.data ? (
        <>
          {exit.data.defaulter_confirmed_on ? <p>{df.currentlyConfirmed(formatDate(exit.data.defaulter_confirmed_on))}</p> : null}
          {isVersionConflict(error) ? <Alert tone="attention" title={df.conflict} /> : null}
          <SpecForm
            sections={[{ specs: [{ name: "defaulter_confirmed_on", kind: "date", label: df.knownAliveOn, required: true }] }]}
            initial={{ defaulter_confirmed_on: exit.data.defaulter_confirmed_on ?? utcToday() }}
            submitLabel={df.confirmSubmit}
            state={saveState(mutation)}
            error={isVersionConflict(error) ? null : error}
            onSubmit={(values) => {
              if (mutation.isPending) return;
              setError(null);
              mutation.mutate(values.defaulter_confirmed_on ?? "");
            }}
            onCancel={onClose}
          />
        </>
      ) : null}
    </Dialog>
  );
}

function Row({ item, onConfirm }: { item: Defaulter; onConfirm: (exitId: string) => void }) {
  const access = useAccess();
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Link to={`/app/otp/${item.otp_admission_id}`} className="text-lg font-semibold text-brand-800 underline">
          {fullName(item.child)}
        </Link>
        <span className="text-sm text-slate-700">{item.service_location.name}</span>
      </div>
      <p className="text-slate-800">
        {df.exitedOn(formatDate(item.exit_date))} {df.daysSinceExit(item.days_since_exit)}
      </p>
      <p className="text-sm text-slate-800">
        {df.confirmation}: {df.confirmationStatus[item.defaulter_confirmation]}
        {item.death_reported ? ` · ${df.deathReported}` : ""}
      </p>
      {item.default_reason_as_recorded ? (
        <p className="text-sm text-slate-700">
          {t.exit.defaultReason}: {item.default_reason_as_recorded}
        </p>
      ) : null}
      {item.home_visits_visible && item.latest_home_visit ? (
        <Link to={`/app/home-visits/${item.latest_home_visit.id}`} className="text-sm text-brand-800 underline">
          {df.latestHomeVisit(t.homeVisit.statusLabel[item.latest_home_visit.status] ?? item.latest_home_visit.status, formatDate(item.latest_home_visit.visited_on ?? item.latest_home_visit.requested_on))}
        </Link>
      ) : null}
      {item.returned_admission_id ? (
        <Link to={`/app/otp/${item.returned_admission_id}`} className="text-sm text-brand-800 underline">
          {df.returned}
        </Link>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {access.can("otp.exits.correct") && !item.death_reported ? <Button onClick={() => onConfirm(item.otp_exit_record_id)}>{df.confirmAction}</Button> : null}
        <LinkButton to={`/app/otp/${item.otp_admission_id}/exit`}>{df.openExit}</LinkButton>
      </div>
    </li>
  );
}

/** DEF-01 */
export function DefaultersPage() {
  const id = useId();
  const { siteId } = useWorkingSite();
  const facilities = useFacilities();
  const [draft, setDraft] = useState<DefaulterForm>({ site: siteId ?? "", exitFrom: "", exitTo: "", confirmation: "", deathReported: "" });
  const [applied, setApplied] = useState<DefaulterForm>(draft);
  const [page, setPage] = useState(1);
  const [confirmFor, setConfirmFor] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const filters = toDefaulterFilters(applied);
  const query = useQuery({ queryKey: ["defaulters", filters, page], queryFn: () => listDefaulters(filters, page) });
  const pages = query.data ? Math.max(1, Math.ceil(query.data.total / 25)) : 1;
  const select = (key: keyof DefaulterForm, label: string, options: { value: string; label: string }[]) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${key}`} className="font-semibold">
        {label}
      </label>
      <select id={`${id}-${key}`} className={inputClass} value={draft[key]} onChange={(event) => setDraft({ ...draft, [key]: event.target.value })}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  );
  return (
    <>
      <PageHeader title={t.titles.defaulters} />
      <div className="flex flex-col gap-4">
        <Section title={t.followUp.filters}>
          <form
            className="grid grid-cols-1 gap-4 md:grid-cols-2"
            onSubmit={(event) => {
              event.preventDefault();
              setApplied(draft);
              setPage(1);
            }}
          >
            {select("site", t.followUp.site, [{ value: "", label: t.nav.allSites }, ...(facilities.data?.items ?? []).map((site) => ({ value: site.id, label: site.name }))])}
            {select("confirmation", df.confirmation, [
              { value: "", label: t.followUp.any },
              { value: "confirmed", label: df.confirmationStatus.confirmed as string },
              { value: "unconfirmed", label: df.confirmationStatus.unconfirmed as string },
            ])}
            <div className="flex flex-col gap-1">
              <label htmlFor={`${id}-from`} className="font-semibold">
                {df.exitFrom}
              </label>
              <input id={`${id}-from`} type="date" max={utcToday()} className={`${inputClass} max-w-52`} value={draft.exitFrom} onChange={(event) => setDraft({ ...draft, exitFrom: event.target.value })} />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor={`${id}-to`} className="font-semibold">
                {df.exitTo}
              </label>
              <input id={`${id}-to`} type="date" max={utcToday()} className={`${inputClass} max-w-52`} value={draft.exitTo} onChange={(event) => setDraft({ ...draft, exitTo: event.target.value })} />
            </div>
            {select("deathReported", df.deathReportedFilter, [
              { value: "", label: t.followUp.any },
              { value: "yes", label: t.app.yes },
              { value: "no", label: t.app.no },
            ])}
            <div className="md:col-span-2">
              <Button type="submit" variant="primary">
                {t.followUp.apply}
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
              {query.data.items.length === 0 ? (
                <div className="mt-2">
                  <EmptyState>{df.none}</EmptyState>
                </div>
              ) : (
                <ul className="divide-y divide-slate-200">
                  {query.data.items.map((item) => (
                    <Row key={item.otp_exit_record_id} item={item} onConfirm={(exitId) => { setNotice(null); setConfirmFor(exitId); }} />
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
      {confirmFor ? (
        <ConfirmAliveDialog
          exitId={confirmFor}
          open
          onClose={() => setConfirmFor(null)}
          onSaved={() => {
            setConfirmFor(null);
            setNotice(df.confirmed);
          }}
        />
      ) : null}
    </>
  );
}
