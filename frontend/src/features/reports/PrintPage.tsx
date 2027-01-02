// RPT-03: the print view, A4 landscape, in the layout of 2010 Annex 9 (Annex 10 rows for an LGA
// or a State). Printed by the browser (index.css @page). No child's name, no navigation and no
// button on paper. HIV totals only when ticked (P74). No emblem or logo.
import { useState } from "react";
import { Button } from "../../components/Button";
import { PageHeader } from "../../components/Layout";
import { formatMonth, formatTimestamp } from "../../lib/dates";
import { t } from "../../text/en";
import { hasHiv, useMonthly, useReportChoice, type AnyMonthlyReport, type Rates } from "./api";
import { ReportControls, ReportState, ReportTabs, targetText } from "./parts";
import { RowsTable, visibleColumns } from "./ReportPage";

const r = t.reports;
const RATE_OF: Partial<Record<string, keyof Rates>> = { e1: "recovered", e2: "died", e3: "defaulter", e4: "non_recovered" };

function PrintSheet({ report, includeHiv }: { report: AnyMonthlyReport; includeHiv: boolean }) {
  const totals = report.totals;
  const columns = visibleColumns(totals);
  const { place, lga, state } = report.place;
  const rates = totals.rates;
  return (
    <article className="print-sheet flex flex-col gap-3 bg-white p-4 text-slate-900 print:p-0">
      <header className="text-center">
        <h2 className="text-xl font-bold">{r.printHeading}</h2>
        <p>{r.printSubheading}</p>
      </header>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
        <div>
          <dt className="font-semibold">{r.printFacility}</dt>
          <dd>{place?.name ?? r.allPlaces}</dd>
        </div>
        <div>
          <dt className="font-semibold">{r.lga}</dt>
          <dd>{lga?.name ?? "–"}</dd>
        </div>
        <div>
          <dt className="font-semibold">{r.state}</dt>
          <dd>{state?.name ?? "–"}</dd>
        </div>
        <div>
          <dt className="font-semibold">{r.printMonth}</dt>
          <dd>{formatMonth(report.month)}</dd>
        </div>
      </dl>
      <div className="overflow-x-auto print:overflow-visible" tabIndex={0} role="region" aria-label={r.tableScroll}>
        <table className="w-full min-w-[56rem] border-collapse border border-slate-500 text-xs print:min-w-0">
          <caption className="sr-only">{r.table}</caption>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.key} scope="col" className="border border-slate-500 px-1 py-1 text-left align-bottom">
                  <span className="block text-sm">{r.columns[column.key]?.letter}</span>
                  <span className="block font-normal">{r.columns[column.key]?.name}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              {columns.map((column) => {
                const rate = RATE_OF[column.key];
                return (
                  <td key={column.key} className="border border-slate-500 px-1 py-1 align-top text-sm tabular-nums">
                    {totals[column.key as keyof typeof totals] as number}
                    {rate ? (
                      <span className="block text-xs">{rates ? `${rates[rate].percentage} %` : r.noDischarges}</span>
                    ) : null}
                  </td>
                );
              })}
            </tr>
          </tbody>
        </table>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 print:grid-cols-3">
        <table className="border-collapse border border-slate-500 text-xs">
          <caption className="text-left text-sm font-semibold">{r.targets}</caption>
          <thead>
            <tr>
              <th scope="col" className="border border-slate-500 px-1 text-left" />
              <th scope="col" className="border border-slate-500 px-1 text-left">
                {r.rate}
              </th>
              <th scope="col" className="border border-slate-500 px-1 text-left">
                {r.target}
              </th>
            </tr>
          </thead>
          <tbody>
            {(["recovered", "died", "defaulter", "non_recovered"] as const).map((name) => (
              <tr key={name}>
                <th scope="row" className="border border-slate-500 px-1 text-left font-normal">
                  {r.rateNames[name]}
                </th>
                <td className="border border-slate-500 px-1">
                  {rates ? r.rateValue(rates[name].percentage, rates[name].count, rates[name].denominator) : r.noDischarges}
                </td>
                <td className="border border-slate-500 px-1">
                  {rates ? `${targetText(rates[name].target)}${rates[name].result ? ` – ${r.result[rates[name].result as string]}` : ""}` : "–"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <table className="border-collapse border border-slate-500 text-xs">
          <caption className="text-left text-sm font-semibold">{r.newCasesBySex}</caption>
          <tbody>
            {(["male", "female", "not_recorded", "total"] as const).map((key) => (
              <tr key={key}>
                <th scope="row" className="border border-slate-500 px-1 text-left font-normal">
                  {r.sex[key]}
                </th>
                <td className="border border-slate-500 px-1 tabular-nums">{report.new_cases_by_sex[key]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <table className="border-collapse border border-slate-500 text-xs">
          <caption className="text-left text-sm font-semibold">{r.rutf}</caption>
          <tbody>
            <tr>
              <th scope="row" className="border border-slate-500 px-1 text-left font-normal">
                {r.rutfStockStart}
              </th>
              <td className="border border-slate-500 px-1">{r.notInSystem}</td>
            </tr>
            <tr>
              <th scope="row" className="border border-slate-500 px-1 text-left font-normal">
                {r.rutfReceived}
              </th>
              <td className="border border-slate-500 px-1">{r.notInSystem}</td>
            </tr>
            <tr>
              <th scope="row" className="border border-slate-500 px-1 text-left font-normal">
                {r.rutfConsumption}
              </th>
              <td className="border border-slate-500 px-1 tabular-nums">
                {report.rutf.sachets_given}
                {report.rutf.boxes_given !== null && report.rutf.sachets_per_box !== null ? ` (${r.rutfBoxesOf(report.rutf.boxes_given, report.rutf.sachets_per_box)})` : ""}
              </td>
            </tr>
            <tr>
              <th scope="row" className="border border-slate-500 px-1 text-left font-normal">
                {r.rutfStockEnd}
              </th>
              <td className="border border-slate-500 px-1">{r.notInSystem}</td>
            </tr>
          </tbody>
        </table>
      </div>
      {includeHiv && hasHiv(report) ? (
        <p className="text-sm">
          {r.hiv}: {r.hivTested} {report.hiv.tested}; {r.hivPositive} {report.hiv.positive}; {r.hivNegative} {report.hiv.negative}; {r.hivNoDate}{" "}
          {report.hiv.no_test_date}
        </p>
      ) : (
        <p className="text-sm">{r.hivNotIncluded}</p>
      )}
      {report.row_level !== "site" || report.rows.length > 1 ? <RowsTable report={report} columns={columns} /> : null}
      <p className="text-xs">{r.sitesWithRecords(report.sites_with_records)}</p>
      <div className="mt-4 grid grid-cols-3 gap-6 text-sm">
        <p className="border-t border-slate-700 pt-1">{r.officer}</p>
        <p className="border-t border-slate-700 pt-1">{r.signature}</p>
        <p className="border-t border-slate-700 pt-1">{r.date}</p>
      </div>
      <footer className="mt-2 text-xs">
        <p>{r.printedFrom(formatTimestamp(report.calculated_at))}</p>
        {report.month_complete ? null : <p className="font-bold">{r.notFinal}</p>}
      </footer>
    </article>
  );
}

export function PrintPage() {
  const choice = useReportChoice();
  const report = useMonthly(choice.month, choice.place);
  const [includeHiv, setIncludeHiv] = useState(false);
  return (
    <>
      <div className="print:hidden">
        <PageHeader title={r.printTitle} />
      </div>
      <div className="flex flex-col gap-4">
        <ReportTabs current="print" query={choice.query()} />
        <ReportControls month={choice.month} place={choice.place} onChange={choice.choose} />
        <ReportState query={report}>
          {report.data ? (
            <>
              <div className="flex flex-wrap items-center gap-4 print:hidden">
                {hasHiv(report.data) ? (
                  <label className="flex min-h-11 items-center gap-2">
                    <input type="checkbox" className="size-5" checked={includeHiv} onChange={(event) => setIncludeHiv(event.target.checked)} />
                    {r.includeHiv}
                  </label>
                ) : null}
                <Button variant="primary" onClick={() => window.print()}>
                  {r.printNow}
                </Button>
                {report.data.month_complete ? null : <p className="font-semibold text-attention-900">{r.notFinished}</p>}
              </div>
              <PrintSheet report={report.data} includeHiv={includeHiv} />
            </>
          ) : null}
        </ReportState>
      </div>
    </>
  );
}
