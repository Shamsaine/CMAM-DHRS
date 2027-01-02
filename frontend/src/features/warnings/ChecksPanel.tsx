// WRN-01: checks against the national guideline, shown as the server returns them.
// Never a tick, a score or a reassuring summary. A failed load never looks like "no warning".
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { Button } from "../../components/Button";
import { Alert, ErrorState, LoadingState } from "../../components/Feedback";
import { formatDate, isIsoDate } from "../../lib/dates";
import { t } from "../../text/en";
import { getWarnings, type WarningItem, type Warnings } from "../otp/api";

// The full note is shown on the first view of each record in this tab, its short form after that.
const seenNotes = new Set<string>();

export function checksQueryKey(admissionId: string) {
  return ["otp", admissionId, "warnings"] as const;
}

export function useWarnings(admissionId: string) {
  return useQuery({ queryKey: checksQueryKey(admissionId), queryFn: () => getWarnings(admissionId) });
}

function firstSentence(note: string): string {
  const match = /^(.+?[.!?])(\s|$)/.exec(note);
  return match?.[1] ?? note;
}

export function codeName(code: string): string {
  return t.checks.names[code] ?? `${t.checks.unknownCode} ${code}`;
}

const CRITERION_NAMES: Record<string, string> = {
  oedema: t.admission.criterionOedema,
  muac: t.admission.criterionMuac,
  wfh: t.admission.criterionWfh,
};

/** The unit implied by the ending of a value's name, if any. */
function unitOf(key: string): string | null {
  const u = t.checks.units;
  if (key.endsWith("g_per_kg_per_week")) return u.gPerKgPerWeek;
  if (key.endsWith("_kg")) return u.kg;
  if (key.endsWith("_mm")) return u.mm;
  if (key.endsWith("_cm")) return u.cm;
  if (key.endsWith("_c")) return u.celsius;
  if (key.endsWith("per_minute")) return u.perMinute;
  if (key === "age_months" || key === "below_months") return u.months;
  if (key.startsWith("days_") || key.endsWith("_days") || key === "within_days") return u.days;
  if (key.startsWith("weeks_since")) return u.weeks;
  return null;
}

/** A plain label with its unit, for example "Latest weight (kg)". Unknown names are spaced out. */
function humanKey(key: string): string {
  const known = t.checks.valueLabels[key];
  const spaced = key.replace(/_/g, " ");
  const name = known ?? spaced.charAt(0).toUpperCase() + spaced.slice(1);
  const unit = unitOf(key);
  return unit ? `${name} (${unit})` : name;
}

function renderValue(value: unknown): ReactNode {
  if (value === null || value === undefined || value === "") return t.app.notRecorded;
  if (typeof value === "string") return isIsoDate(value) ? formatDate(value) : value;
  if (typeof value === "boolean") return value ? t.app.yes : t.app.no;
  if (typeof value === "number") return String(value);
  if (Array.isArray(value)) {
    if (value.every((item) => typeof item !== "object" || item === null)) return value.map((item) => renderValue(item)).join(", ");
    return (
      <ul className="list-disc pl-5">
        {value.map((item, index) => (
          <li key={index}>{renderValue(item)}</li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className="pl-2">
        {Object.entries(value as Record<string, unknown>).map(([key, inner]) => (
          <div key={key} className="flex flex-wrap gap-1">
            <dt className="text-slate-700">{humanKey(key)}:</dt>
            <dd>{(key === "criterion" || key === "admission_criterion") && typeof inner === "string" ? (CRITERION_NAMES[inner] ?? inner) : renderValue(inner)}</dd>
          </div>
        ))}
      </dl>
    );
  }
  return String(value);
}

interface Criterion {
  admission_criterion?: string;
  criterion?: string;
  status?: string;
  dates?: string[];
}

function DischargeCriteria({ criteria }: { criteria: Criterion[] }) {
  return (
    <table className="mt-2 w-full text-left text-sm">
      <caption className="sr-only">{t.checks.groups.discharge_check}</caption>
      <thead>
        <tr className="border-b border-slate-300 text-slate-700">
          <th className="py-1 pr-2">{t.checks.criterion}</th>
          <th className="py-1 pr-2">{t.checks.status.met} / {t.checks.status.not_met}</th>
          <th className="py-1">{t.checks.dates}</th>
        </tr>
      </thead>
      <tbody>
        {criteria.map((criterion, index) => (
          <tr key={index} className="border-b border-slate-200 align-top">
            <td className="py-1 pr-2">
              {criterion.criterion}
              {criterion.admission_criterion ? (
                <span className="block text-xs text-slate-700">{t.checks.basis[criterion.admission_criterion] ?? criterion.admission_criterion}</span>
              ) : null}
            </td>
            <td className="py-1 pr-2 font-semibold">{t.checks.status[criterion.status ?? ""] ?? criterion.status}</td>
            <td className="py-1">{(criterion.dates ?? []).map(formatDate).join(", ")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Item({ item, admissionId }: { item: WarningItem; admissionId: string }) {
  const values = item.values as Record<string, unknown>;
  const criteria = item.code === "DISCHARGE_CRITERIA" && Array.isArray(values.criteria) ? (values.criteria as Criterion[]) : null;
  const otherValues = Object.entries(values).filter(([key]) => !(criteria && key === "criteria"));
  return (
    <li className="rounded-lg border border-slate-300 bg-white p-3">
      <h4 className="font-bold">{codeName(item.code)}</h4>
      <p className="mt-1 whitespace-pre-line">{item.message}</p>
      {criteria ? <DischargeCriteria criteria={criteria} /> : null}
      {otherValues.length > 0 ? (
        <div className="mt-2 text-sm">
          <p className="font-semibold">{t.checks.valuesUsed}</p>
          {renderValue(Object.fromEntries(otherValues))}
        </div>
      ) : null}
      <p className="mt-2 text-xs text-slate-700">
        {t.checks.source}: {item.source_reference}
      </p>
      {item.action === "refer_sc" ? (
        <Link to={`/app/otp/${admissionId}/transfers/new`} className="mt-2 inline-block text-brand-800 underline">
          {t.checks.openTransfer}
        </Link>
      ) : null}
      {item.action === "home_visit" ? (
        <Link to={`/app/otp/${admissionId}/home-visits/new`} className="mt-2 inline-block text-brand-800 underline">
          {t.checks.openHomeVisit}
        </Link>
      ) : null}
    </li>
  );
}

function Note({ admissionId, note }: { admissionId: string; note: string }) {
  const [firstView] = useState(() => {
    const first = !seenNotes.has(admissionId);
    seenNotes.add(admissionId);
    return first;
  });
  const [full, setFull] = useState(firstView);
  const short = firstSentence(note);
  return (
    <div className="text-sm text-slate-800">
      <p>{full || short === note ? note : short}</p>
      {short !== note ? (
        <Button variant="quiet" className="px-0" onClick={() => setFull((value) => !value)} aria-expanded={full}>
          {full ? t.app.showLess : t.checks.showFullNote}
        </Button>
      ) : null}
    </div>
  );
}

export function ChecksView({ data, admissionId }: { data: Warnings; admissionId: string }) {
  if (data.enrollment_status === "ended") {
    return <p className="text-slate-800">{data.note}</p>;
  }
  const groups: { action: string; items: WarningItem[] }[] = [];
  for (const item of data.warnings) {
    const group = groups.find((entry) => entry.action === item.action);
    if (group) group.items.push(item);
    else groups.push({ action: item.action, items: [item] });
  }
  return (
    <div className="flex flex-col gap-4">
      <Note admissionId={admissionId} note={data.note} />
      <p className="text-xs text-slate-700">
        {t.checks.evaluatedOn(formatDate(data.evaluated_on))} {data.rule_set_code ?? ""} {data.rule_set_status ? `(${data.rule_set_status})` : ""}
      </p>
      {groups.length === 0 ? (
        <Alert tone="neutral" title={t.checks.noWarning(data.cannot_be_checked.length)} />
      ) : (
        groups.map((group) => (
          <section key={group.action} aria-labelledby={`checks-${group.action}`}>
            <h3 id={`checks-${group.action}`} className="mb-2 font-bold text-slate-900">
              {t.checks.groups[group.action] ?? group.action}
            </h3>
            <ul className="flex flex-col gap-2">
              {group.items.map((item, index) => (
                <Item key={`${item.code}-${index}`} item={item} admissionId={admissionId} />
              ))}
            </ul>
          </section>
        ))
      )}
      <details className="rounded-lg border border-slate-300 bg-white p-3">
        <summary className="min-h-11 cursor-pointer py-2 font-semibold">{t.checks.cannotBeChecked(data.cannot_be_checked.length)}</summary>
        <ul className="mt-2 flex flex-col gap-1">
          {data.cannot_be_checked.map((item) => (
            <li key={item.code}>
              <span className="font-semibold">{codeName(item.code)}</span>: {t.checks.reason[item.reason] ?? item.reason}
            </li>
          ))}
        </ul>
      </details>
      <details className="rounded-lg border border-slate-300 bg-white p-3">
        <summary className="min-h-11 cursor-pointer py-2 font-semibold">{t.checks.notCovered(data.not_covered.length)}</summary>
        <ul className="mt-2 flex flex-col gap-2">
          {data.not_covered.map((item, index) => (
            <li key={index}>
              <span className="font-semibold">{item.criterion}</span>
              <span className="block text-sm text-slate-700">{item.source}</span>
              {item.note ? <span className="block text-sm">{item.note}</span> : null}
            </li>
          ))}
        </ul>
      </details>
      <details className="rounded-lg border border-slate-300 bg-white p-3">
        <summary className="min-h-11 cursor-pointer py-2 font-semibold">{t.checks.checkedWithout(data.checked_without_warning.length)}</summary>
        <ul className="mt-2 list-disc pl-6">
          {data.checked_without_warning.map((code) => (
            <li key={code}>{codeName(code)}</li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** Beside the exit form: the discharge criteria from the checks, as sent; never a verdict. */
export function DischargeCriteriaPanel({ admissionId }: { admissionId: string }) {
  const query = useWarnings(admissionId);
  const item = query.data?.warnings.find((warning) => warning.code === "DISCHARGE_CRITERIA");
  return (
    <section aria-labelledby="discharge-title" className="rounded-lg border border-slate-300 bg-slate-50 p-3">
      <h3 id="discharge-title" className="font-semibold">
        {t.checks.groups.discharge_check}
      </h3>
      {query.isPending ? <LoadingState label={t.checks.loading} /> : null}
      {query.isError ? <ErrorState error={query.error} title={t.checks.failed} onRetry={() => void query.refetch()} /> : null}
      {query.data && item ? (
        <ul className="mt-2">
          <Item item={item} admissionId={admissionId} />
        </ul>
      ) : null}
      {query.data && !item ? (
        <p className="mt-1 text-sm text-slate-800">
          {t.checks.noDischargeItem}{" "}
          <Link to={`/app/otp/${admissionId}/checks`} className="text-brand-800 underline">
            {t.checks.openChecks}
          </Link>
        </p>
      ) : null}
    </section>
  );
}

export function ChecksPanel({ admissionId }: { admissionId: string }) {
  const query = useWarnings(admissionId);
  return (
    <section aria-labelledby="checks-title" className="rounded-xl border-2 border-slate-300 bg-slate-50 p-4 md:p-5">
      <h2 id="checks-title" className="mb-3 text-lg font-bold">
        {t.checks.title}
      </h2>
      {query.isPending ? <LoadingState label={t.checks.loading} /> : null}
      {query.isError ? <ErrorState error={query.error} title={t.checks.failed} onRetry={() => void query.refetch()} /> : null}
      {query.data ? <ChecksView data={query.data} admissionId={admissionId} /> : null}
    </section>
  );
}
