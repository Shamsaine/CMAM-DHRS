import { useQuery } from "@tanstack/react-query";
import { useId, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { useFacilities } from "../../app/AppLayout";
import { Button, LinkButton } from "../../components/Button";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { inputClass } from "../../components/Field";
import { PageHeader, Section } from "../../components/Layout";
import { formatDate } from "../../lib/dates";
import { t } from "../../text/en";
import { fullName } from "../patients/api";
import { setPendingSearch } from "../patients/PatientsPage";
import { useAccess } from "../shared/access";
import { useWorkingSite } from "../shared/workingSite";
import { allPendingTransfers, childrenInOtp, openHomeVisits, type TransferListItem } from "./api";

interface Line {
  key: string;
  to: string;
  name: string;
  detail: string;
}

function ShortList({
  title,
  query,
  seeAll,
}: {
  title: string;
  query: { isPending: boolean; isError: boolean; error: unknown; refetch: () => unknown; data?: { total: number; lines: Line[] } };
  seeAll: string;
}) {
  let body: ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  else if (!query.data || query.data.lines.length === 0) body = <EmptyState>{t.home.noneInList}</EmptyState>;
  else
    body = (
      <ul className="flex flex-col divide-y divide-slate-200">
        {query.data.lines.map((line) => (
          <li key={line.key} className="py-2">
            <Link to={line.to} className="font-semibold text-brand-800 underline">
              {line.name}
            </Link>
            <span className="block text-sm text-slate-700">{line.detail}</span>
          </li>
        ))}
      </ul>
    );
  return (
    <Section title={title}>
      {query.data ? <p className="mb-2 text-sm text-slate-700">{t.app.total(query.data.total)}</p> : null}
      {body}
      <Link to={seeAll} className="mt-2 inline-block text-brand-800 underline">
        {t.app.seeAll}
      </Link>
    </Section>
  );
}

function transferLines(items: TransferListItem[]): { total: number; lines: Line[] } {
  return {
    total: items.length,
    lines: items.slice(0, 5).map((item) => ({
      key: item.id,
      to: `/app/transfers/${item.id}`,
      name: fullName(item.child),
      detail: [
        `${item.origin.name} → ${item.destination?.name ?? ""}`,
        formatDate(item.transfer_date),
        item.days_since_transfer !== null ? t.home.daysSinceTransfer(item.days_since_transfer) : null,
      ]
        .filter(Boolean)
        .join(" · "),
    })),
  };
}

/** FLD-01 */
export function HomePage() {
  const id = useId();
  const navigate = useNavigate();
  const access = useAccess();
  const { siteId } = useWorkingSite();
  const facilities = useFacilities();
  const [search, setSearch] = useState("");

  const inOtp = useQuery({
    queryKey: ["home", "in-otp", siteId],
    queryFn: async () => {
      const page = await childrenInOtp(siteId);
      return {
        total: page.total,
        lines: page.items.map((item) => ({
          key: item.otp_admission_id,
          to: `/app/otp/${item.otp_admission_id}`,
          name: fullName(item.child),
          detail: `${item.service_location.name} · ${t.home.daysSinceLastAttended(item.days_since_last_attended)}`,
        })),
      };
    },
  });
  const pending = useQuery({ queryKey: ["home", "pending-transfers"], queryFn: allPendingTransfers, enabled: access.can("transfers.read") || !access.data });
  const homeVisits = useQuery({
    queryKey: ["home", "home-visits", siteId],
    queryFn: async () => {
      const page = await openHomeVisits(siteId);
      return {
        total: page.total,
        lines: page.items.map((item) => ({
          key: item.id,
          to: `/app/home-visits/${item.id}`,
          name: fullName(item.child),
          detail: `${item.service_location.name} · ${formatDate(item.requested_on)}`,
        })),
      };
    },
  });

  const toHere = pending.data ? transferLines(pending.data.filter((item) => !siteId || item.destination?.location_id === siteId)) : undefined;
  const fromHere = pending.data ? transferLines(pending.data.filter((item) => !siteId || item.origin.location_id === siteId)) : undefined;
  const noFacility = facilities.data && facilities.data.items.length === 0;

  return (
    <>
      <PageHeader title={t.titles.home} />
      <div className="flex flex-col gap-4">
        {noFacility ? (
          <Alert tone="attention" title={t.device.noSiteYet}>
            <LinkButton to="/app/sites" className="mt-2">
              {t.device.addSites}
            </LinkButton>
          </Alert>
        ) : null}
        {!siteId ? <Alert tone="info" title={t.home.allSitesNote} /> : null}
        <Section>
          <form
            role="search"
            className="flex flex-col gap-2 sm:flex-row sm:items-end"
            onSubmit={(event) => {
              event.preventDefault();
              if (!search.trim()) return;
              setPendingSearch(search.trim());
              navigate("/app/patients");
            }}
          >
            <div className="flex flex-1 flex-col gap-1">
              <label htmlFor={id} className="font-semibold">
                {t.home.search}
              </label>
              <input id={id} type="search" autoComplete="off" className={inputClass} placeholder={t.home.searchPlaceholder} value={search} maxLength={200} onChange={(event) => setSearch(event.target.value)} />
            </div>
            <Button type="submit" variant="primary">
              {t.patients.search}
            </Button>
          </form>
          {/* Search first: staff look for the child before registering a new one. */}
          {access.can("patients.create") ? (
            <LinkButton to="/app/patients/new" className="mt-3">
              {t.home.register}
            </LinkButton>
          ) : null}
        </Section>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <ShortList title={t.home.inOtp} query={inOtp} seeAll="/app/follow-up" />
          <ShortList title={t.home.onTheWay} query={{ ...pending, data: toHere }} seeAll="/app/transfers" />
          <ShortList title={t.home.sentNotArrived} query={{ ...pending, data: fromHere }} seeAll="/app/transfers" />
          <ShortList title={t.home.openHomeVisits} query={homeVisits} seeAll="/app/follow-up" />
        </div>
        {siteId && pending.data ? <p className="text-sm text-slate-700">{t.home.transfersLoadedNote}</p> : null}
        {siteId && access.can("reports.read") ? (
          <p>
            <Link to={`/app/reports?${new URLSearchParams({ place: siteId }).toString()}`} className="font-semibold text-brand-800 underline">
              {t.home.monthlyReport}
            </Link>
          </p>
        ) : null}
      </div>
    </>
  );
}
