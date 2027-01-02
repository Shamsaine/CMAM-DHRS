// RPT-01: the national monthly CMAM summary (2010 Annex 9) for a place and a month.
// The server counts every number; this page only shows them (decision register P64-P80).
import { Link } from "react-router";
import { LinkButton } from "../../components/Button";
import { Alert } from "../../components/Feedback";
import { PageHeader, Section } from "../../components/Layout";
import { formatDate } from "../../lib/dates";
import { t } from "../../text/en";
import { useAccess } from "../shared/access";
import { hasHiv, useMonthly, useReportChoice, type AnyMonthlyReport, type Line, type Rates, type Totals } from "./api";
import { Count, Missing, RateText, ReportControls, ReportHeading, ReportState, ReportTabs } from "./parts";

const r = t.reports;

/** The Annex 9 columns in printed order; "not classified" only when it is not zero. */
export const COLUMNS: { key: keyof Totals & string; line: Line }[] = [
  { key: "a", line: "a" },
  { key: "b1", line: "b1" },
  { key: "b2", line: "b2" },
  { key: "c", line: "c" },
  { key: "not_classified", line: "nc" },
  { key: "d", line: "d" },
  { key: "e1", line: "e1" },
  { key: "e2", line: "e2" },
  { key: "e3", line: "e3" },
  { key: "e4", line: "e4" },
  { key: "f", line: "f" },
  { key: "g", line: "g" },
  { key: "h", line: "h" },
];
const RATE_OF: Partial<Record<string, keyof Rates>> = { e1: "recovered", e2: "died", e3: "defaulter", e4: "non_recovered" };
const EXIT_LINES: Line[] = ["e1", "e2", "e3", "e4", "g", "ux", "k1", "k2"];
const TRANSFER_LINES: Line[] = ["f", "g", "ux"];

/** Where a number opens its list; null when the account may not see the children (P77). */
export function useListHref(query: (extra?: Record<string, string>) => string) {
  const access = useAccess();
  return (line: Line): string | null => {
    if (!access.can("otp.admissions.read")) return null;
    if (EXIT_LINES.includes(line) && !access.can("otp.exits.read")) return null;
    if (TRANSFER_LINES.includes(line) && !access.can("transfers.read")) return null;
    return `/app/reports/children?${query({ line })}`;
  };
}

export function visibleColumns(totals: Totals) {
  return COLUMNS.filter((column) => column.key !== "not_classified" || totals.not_classified !== 0);
}

function value(totals: Totals, key: string): number {
  return totals[key as keyof Totals] as number;
}

function AnnexTable({ totals, href }: { totals: Totals; href: (line: Line) => string | null }) {
  const columns = visibleColumns(totals);
  return (
    <div className="hidden overflow-x-auto rounded focus-visible:outline-2 md:block" tabIndex={0} role="region" aria-label={r.tableScroll}>
      <table className="w-full min-w-[56rem] border-collapse text-sm">
        <caption className="mb-2 text-left font-semibold">{r.table}</caption>
        <thead>
          <tr className="border-b-2 border-slate-400 align-bottom">
            {columns.map((column) => (
              <th key={column.key} scope="col" className="px-2 py-1 text-left font-semibold">
                <span className="block text-base">{r.columns[column.key]?.letter}</span>
                <span className="block font-normal text-slate-700">{r.columns[column.key]?.name}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr className="align-top">
            {columns.map((column) => {
              const rate = RATE_OF[column.key];
              const rates = totals.rates;
              return (
                <td key={column.key} className="px-2 py-2 text-base">
                  <Count value={value(totals, column.key)} line={column.line} name={r.lines[column.line] ?? column.key} href={href(column.line)} />
                  {rate ? (
                    <span className="mt-1 block text-sm text-slate-700">
                      {rates ? r.rateValue(rates[rate].percentage, rates[rate].count, rates[rate].denominator) : <Missing kind="noDischarges" />}
                    </span>
                  ) : null}
                  {column.key === "f" && totals.f !== 0 ? (
                    <span className="mt-1 block text-sm text-slate-700">
                      {r.fInpatient(totals.f_inpatient)}; {r.fOutpatient(totals.f_outpatient)}
                    </span>
                  ) : null}
                </td>
              );
            })}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** On a phone: the same lines as a list, in the order A to H. */
function PhoneList({ totals, href }: { totals: Totals; href: (line: Line) => string | null }) {
  return (
    <dl className="divide-y divide-slate-200 md:hidden">
      {visibleColumns(totals).map((column) => (
        <div key={column.key} className="flex items-start justify-between gap-3 py-2">
          <dt className="min-w-0">
            <span className="font-semibold">{r.columns[column.key]?.letter} </span>
            {r.columns[column.key]?.name}
          </dt>
          <dd className="shrink-0 text-right text-lg">
            <Count value={value(totals, column.key)} line={column.line} name={r.lines[column.line] ?? column.key} href={href(column.line)} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Discharges({ totals }: { totals: Totals }) {
  const rates = totals.rates;
  return (
    <Section title={r.discharges} id="discharges">
      <p className="mb-3 text-sm text-slate-700">{r.dischargesIntro}</p>
      {rates ? (
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {(["recovered", "died", "defaulter", "non_recovered"] as const).map((name) => (
            <li key={name} className="rounded-lg border border-slate-200 p-3">
              <p className="font-semibold">{r.rateNames[name]}</p>
              <RateText rate={rates[name]} />
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex flex-col gap-1">
          <Missing kind="noDischarges" />
          <p className="text-sm text-slate-700">{r.noDischargesBody}</p>
        </div>
      )}
      {rates?.recovered.target ? <p className="mt-3 text-sm text-slate-700">{r.provisional(rates.recovered.target.status)}</p> : null}
    </Section>
  );
}

export function RowsTable({
  report,
  columns,
  onPlace,
}: {
  report: AnyMonthlyReport;
  columns: { key: string; line: Line }[];
  onPlace?: (id: string) => string;
}) {
  return (
    <div className="overflow-x-auto rounded focus-visible:outline-2" tabIndex={0} role="region" aria-label={r.rowsScroll}>
      <table className="w-full min-w-[48rem] border-collapse text-sm">
        <caption className="mb-2 text-left font-semibold">
          {r.rowsTable}: {r.rows[report.row_level]}
        </caption>
        <thead>
          <tr className="border-b-2 border-slate-400 text-left">
            <th scope="col" className="px-2 py-1">
              {r.placeColumn}
            </th>
            {columns.map((column) => (
              <th key={column.key} scope="col" className="px-2 py-1" title={r.columns[column.key]?.name}>
                {r.columns[column.key]?.letter || r.columns[column.key]?.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {report.rows.map((row) => (
            <tr key={row.place.id} className="border-b border-slate-200">
              <th scope="row" className="px-2 py-1 text-left font-normal">
                {onPlace ? (
                  <Link to={onPlace(row.place.id)} className="text-brand-800 underline">
                    {row.place.name}
                  </Link>
                ) : (
                  row.place.name
                )}
              </th>
              {columns.map((column) => (
                <td key={column.key} className="px-2 py-1 tabular-nums">
                  {value(row.totals, column.key)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReportBody({ report, href, placeQuery }: { report: AnyMonthlyReport; href: (line: Line) => string | null; placeQuery: (id: string) => string }) {
  const totals = report.totals;
  const sex = report.new_cases_by_sex;
  return (
    <div className="flex flex-col gap-4">
      <Section>
        <ReportHeading report={report} />
      </Section>
      {totals.unexplained_exits !== 0 ? (
        <Alert tone="error" title={r.unexplainedHeading} role="alert">
          <p>{r.unexplainedBody(totals.unexplained_exits)}</p>
          {href("ux") ? (
            <Link to={href("ux") as string} className="text-brand-800 underline">
              {r.lines.ux}
            </Link>
          ) : null}
        </Alert>
      ) : null}
      {report.sites_with_records === 0 ? <Alert tone="neutral" title={r.noRecords} /> : null}
      <Section title={r.table} id="annex">
        <AnnexTable totals={totals} href={href} />
        <PhoneList totals={totals} href={href} />
      </Section>
      {totals.not_classified !== 0 ? (
        <Alert tone="attention" title={r.notClassifiedHeading(totals.not_classified)}>
          <p>{r.notClassifiedBody}</p>
          {href("nc") ? (
            <LinkButton to={href("nc") as string} className="mt-2">
              {r.completeRecords}
            </LinkButton>
          ) : null}
        </Alert>
      ) : null}
      <Discharges totals={totals} />
      <Section title={r.newCasesBySex} id="sex">
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {(["male", "female", "not_recorded", "total"] as const).map((key) => (
            <div key={key}>
              <dt className="text-sm text-slate-700">{r.sex[key]}</dt>
              <dd className="text-lg font-semibold tabular-nums">{sex[key]}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-2 text-sm text-slate-700">{r.relapses(report.relapses)}</p>
        <p className="text-sm text-slate-700">{r.newCasesNote}</p>
      </Section>
      <Section title={r.rutf} id="rutf">
        <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <div>
            <dt className="text-sm text-slate-700">{r.rutfStockStart}</dt>
            <dd>
              <Missing kind="notInSystem" />
            </dd>
          </div>
          <div>
            <dt className="text-sm text-slate-700">{r.rutfReceived}</dt>
            <dd>
              <Missing kind="notInSystem" />
            </dd>
          </div>
          <div>
            <dt className="text-sm text-slate-700">{r.rutfConsumption}</dt>
            <dd className="text-lg font-semibold tabular-nums">{report.rutf.sachets_given}</dd>
          </div>
          <div>
            <dt className="text-sm text-slate-700">{r.rutfBoxes}</dt>
            <dd>
              {report.rutf.boxes_given !== null && report.rutf.sachets_per_box !== null ? (
                r.rutfBoxesOf(report.rutf.boxes_given, report.rutf.sachets_per_box)
              ) : (
                <Missing kind="notRecorded" />
              )}
            </dd>
          </div>
          <div>
            <dt className="text-sm text-slate-700">{r.rutfStockEnd}</dt>
            <dd>
              <Missing kind="notInSystem" />
            </dd>
          </div>
        </dl>
        <p className="mt-2 text-sm text-slate-700">{r.rutfVisitsWithout(report.rutf.visits_without_sachets)}</p>
        <p className="text-sm text-slate-700">{r.rutfNote}</p>
      </Section>
      <Section title={r.changes} id="changes">
        <p className="mb-2 text-sm text-slate-700">{r.changesIntro}</p>
        <dl className="flex flex-col gap-2">
          <div className="flex justify-between gap-3">
            <dt>{r.confirmedAlive}</dt>
            <dd className="text-lg">
              <Count value={report.changes.confirmed_alive} line="k1" name={r.lines.k1 ?? ""} href={href("k1")} />
            </dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt>{r.deathReported}</dt>
            <dd className="text-lg">
              <Count value={report.changes.death_reported} line="k2" name={r.lines.k2 ?? ""} href={href("k2")} />
            </dd>
          </div>
        </dl>
      </Section>
      {hasHiv(report) ? (
        <Section id="hiv">
          <details>
            <summary className="cursor-pointer text-lg font-bold">{r.hiv}</summary>
            <p className="mt-2 text-sm text-slate-700">{r.hivIntro}</p>
            <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div>
                <dt className="text-sm text-slate-700">{r.hivTested}</dt>
                <dd className="text-lg font-semibold tabular-nums">{report.hiv.tested}</dd>
              </div>
              <div>
                <dt className="text-sm text-slate-700">{r.hivPositive}</dt>
                <dd className="text-lg font-semibold tabular-nums">{report.hiv.positive}</dd>
              </div>
              <div>
                <dt className="text-sm text-slate-700">{r.hivNegative}</dt>
                <dd className="text-lg font-semibold tabular-nums">{report.hiv.negative}</dd>
              </div>
              <div>
                <dt className="text-sm text-slate-700">{r.hivNoDate}</dt>
                <dd className="text-lg font-semibold tabular-nums">{report.hiv.no_test_date}</dd>
              </div>
            </dl>
          </details>
        </Section>
      ) : null}
      <Section title={r.rows[report.row_level]} id="rows">
        <RowsTable report={report} columns={visibleColumns(totals)} onPlace={placeQuery} />
        <p className="mt-2 text-sm text-slate-700">{r.sitesWithRecords(report.sites_with_records)}</p>
        <p className="text-sm text-slate-700">{r.sitesWithRecordsNote}</p>
      </Section>
      <Section title={r.about} id="about">
        <ul className="list-disc pl-6 text-slate-800">
          {r.aboutItems.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
        <h3 className="mt-3 font-semibold">{r.notIncludedHeading}</h3>
        <ul className="list-disc pl-6 text-slate-800">
          {report.not_included.map((code) => (
            <li key={code}>{r.notIncluded[code] ?? code}</li>
          ))}
        </ul>
        {report.sending_date ? (
          <p className="mt-3 text-sm text-slate-700">{r.sendingDate(formatDate(report.sending_date.date), r.levels[report.sending_date.level] ?? "")}</p>
        ) : null}
        {report.rule_set.code ? <p className="text-sm text-slate-700">{r.ruleSet(report.rule_set.code, report.rule_set.status ?? "")}</p> : null}
      </Section>
    </div>
  );
}

export function ReportPage() {
  const choice = useReportChoice();
  const report = useMonthly(choice.month, choice.place);
  const href = useListHref(choice.query);
  const placeQuery = (id: string) => `/app/reports?${new URLSearchParams({ month: choice.month, place: id }).toString()}`;
  return (
    <>
      <PageHeader title={r.reportTitle} />
      <div className="flex flex-col gap-4">
        <ReportTabs current="report" query={choice.query()} />
        <ReportControls month={choice.month} place={choice.place} onChange={choice.choose} />
        <ReportState query={report}>{report.data ? <ReportBody report={report.data} href={href} placeQuery={placeQuery} /> : null}</ReportState>
      </div>
    </>
  );
}
