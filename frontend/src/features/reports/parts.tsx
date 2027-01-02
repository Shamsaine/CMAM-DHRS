// Pieces shared by the report, the list, the print view and the overview. They show the numbers
// the server sent; nothing here adds up, divides or judges a number.
import { useId, type ReactNode } from "react";
import { Link } from "react-router";
import { Button, LinkButton } from "../../components/Button";
import { Alert, LoadingState } from "../../components/Feedback";
import { inputClass } from "../../components/Field";
import { currentMonth, formatDate, formatMonth, formatTimestamp } from "../../lib/dates";
import { t } from "../../text/en";
import { usePlaces, type AnyMonthlyReport, type Line, type Rate, type Target } from "./api";

const r = t.reports;

/** The place and month choice. Changing either loads new numbers; old ones are never kept. */
export function ReportControls({
  month,
  place,
  onChange,
}: {
  month: string;
  place: string | null;
  onChange: (next: { month?: string; place?: string | null }) => void;
}) {
  const id = useId();
  const places = usePlaces();
  const items = places.data?.items ?? [];
  const order = ["state", "lga", "ward", "community", "facility"];
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end print:hidden">
      <div className="flex min-w-0 flex-col gap-1">
        <label htmlFor={`${id}-place`} className="font-semibold">
          {r.place}
        </label>
        <select
          id={`${id}-place`}
          className={`${inputClass} max-w-full sm:max-w-80`}
          value={place ?? "all"}
          onChange={(event) => onChange({ place: event.target.value === "all" ? null : event.target.value })}
        >
          <option value="all">{r.allPlaces}</option>
          {order.map((type) => {
            const group = items.filter((item) => item.type === type);
            if (group.length === 0) return null;
            return (
              <optgroup key={type} label={r.placeTypes[type] ?? type}>
                {group.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </optgroup>
            );
          })}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-month`} className="font-semibold">
          {r.month}
        </label>
        <input
          id={`${id}-month`}
          type="month"
          className={`${inputClass} max-w-48`}
          value={month}
          max={currentMonth()}
          onChange={(event) => {
            if (event.target.value) onChange({ month: event.target.value });
          }}
        />
      </div>
    </div>
  );
}

export function placeName(report: Pick<AnyMonthlyReport, "place">): string {
  return report.place.place?.name ?? r.allPlaces;
}

/** Place, LGA, State, month, when it was calculated, and whether the month is finished. */
export function ReportHeading({ report }: { report: AnyMonthlyReport }) {
  const { place, lga, state } = report.place;
  return (
    <div className="flex flex-col gap-1 text-slate-800">
      <p className="text-lg font-semibold">
        {placeName(report)}
        {place ? ` · ${r.placeTypes[place.type] ?? place.type}` : ""} · {formatMonth(report.month)}
      </p>
      {lga && lga.id !== place?.id ? (
        <p>
          {r.lga}: {lga.name}
        </p>
      ) : null}
      {state && state.id !== place?.id ? (
        <p>
          {r.state}: {state.name}
        </p>
      ) : null}
      <p className="text-sm">{r.calculatedOn(formatTimestamp(report.calculated_at))}</p>
      {report.month_complete ? null : (
        <p className="font-semibold text-attention-900" role="note">
          {r.notFinished} {r.countedTo(formatDate(report.counted_to))}
        </p>
      )}
    </div>
  );
}

/** A count. Not zero: it opens the list of children behind it (RPT-02), when lists are allowed. */
export function Count({ value, line, name, href }: { value: number; line: Line; name: string; href: string | null }) {
  if (value === 0 || href === null) return <span className="tabular-nums">{value}</span>;
  return (
    <Link to={href} className="font-semibold text-brand-800 underline tabular-nums" aria-label={r.openList(name, value)} data-line={line}>
      {value}
    </Link>
  );
}

/** "Not in the system yet", "Not recorded" and "No discharges" each look different from 0. */
export function Missing({ kind }: { kind: "notInSystem" | "notRecorded" | "noDischarges" }) {
  if (kind === "notInSystem") {
    return <span className="rounded border border-dashed border-slate-500 px-2 py-0.5 text-sm text-slate-700">{r.notInSystem}</span>;
  }
  if (kind === "noDischarges") {
    return <span className="rounded bg-slate-100 px-2 py-0.5 text-sm font-semibold text-slate-800">{r.noDischarges}</span>;
  }
  return <span className="text-sm italic text-slate-700">{r.notRecorded}</span>;
}

export function targetText(target: Target | null | undefined): string {
  if (!target) return r.noTarget;
  return r.targetText(r.operators[target.operator] ?? target.operator, target.value);
}

/** "33.3 % (1 of 3)", with the target and the result in words. Never colour alone. */
export function RateText({ rate }: { rate: Rate }) {
  return (
    <span className="flex flex-col">
      <span className="font-semibold tabular-nums">{r.rateValue(rate.percentage, rate.count, rate.denominator)}</span>
      <span className="text-sm text-slate-700">
        {r.target}: {targetText(rate.target)}
      </span>
      {rate.result ? (
        <span className={`text-sm font-semibold ${rate.result === "met" ? "text-ok-800" : "text-danger-800"}`}>
          <span aria-hidden="true">{rate.result === "met" ? "✓ " : "✕ "}</span>
          {r.result[rate.result]}
        </span>
      ) : null}
    </span>
  );
}

/** Loading, or "could not be loaded" with a retry. Never zeros or old numbers. */
export function ReportState({ query, children }: { query: { isPending: boolean; isError: boolean; refetch: () => unknown }; children: ReactNode }) {
  if (query.isPending) return <LoadingState />;
  if (query.isError) {
    return (
      <Alert tone="error" title={r.loadFailed} role="alert">
        <Button className="mt-2" onClick={() => void query.refetch()}>
          {r.retry}
        </Button>
      </Alert>
    );
  }
  return <>{children}</>;
}

export function ReportTabs({ current, query }: { current: "report" | "overview" | "print"; query: string }) {
  const tabs: { key: "report" | "overview" | "print"; to: string }[] = [
    { key: "report", to: `/app/reports?${query}` },
    { key: "overview", to: `/app/reports/overview?${query}` },
    { key: "print", to: `/app/reports/print?${query}` },
  ];
  return (
    <nav aria-label={r.reportTitle} className="flex flex-wrap gap-2 print:hidden">
      {tabs.map((tab) => (
        <LinkButton key={tab.key} to={tab.to} variant={tab.key === current ? "primary" : "secondary"} aria-current={tab.key === current ? "page" : undefined}>
          {r.tabs[tab.key]}
        </LinkButton>
      ))}
    </nav>
  );
}
