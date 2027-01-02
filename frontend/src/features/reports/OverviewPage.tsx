// DSH-01 "Overview": six figures for the month, three charts over 12 months, the new cases of the
// month and a table of the places below. Every number comes from the server (trend and monthly
// report); this page adds nothing up, divides nothing and judges nothing. No ranking, no
// forecast, no traffic lights. A month with no discharges is a gap, never 0 %.
import { useId, useState } from "react";
import { Link } from "react-router";
import { BarChart, CountBars, LineChart, type ChartText } from "../../components/charts";
import { Alert } from "../../components/Feedback";
import { inputClass } from "../../components/Field";
import { PageHeader, Section } from "../../components/Layout";
import { formatMonthShort } from "../../lib/dates";
import { t } from "../../text/en";
import { useMonthly, useReportChoice, useTrend, type AnyMonthlyReport, type Rate, type Trend } from "./api";
import { ReportControls, ReportHeading, ReportState, ReportTabs, targetText } from "./parts";

const r = t.reports;

function chartText(yLabel: string, category = r.chartMonth): ChartText {
  return { showTable: r.showTable, unfinished: r.unfinishedMark, yLabel, xLabel: r.chartMonth, category };
}

function Figure({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <p className="text-sm text-slate-700">{label}</p>
      <p className="text-2xl font-bold tabular-nums text-slate-900">{value}</p>
      {detail ? <p className="text-sm text-slate-700">{detail}</p> : null}
    </div>
  );
}

function RateFigure({ name, rate }: { name: string; rate: Rate | undefined }) {
  if (!rate) return <Figure label={r.rateFigure(name)} value={r.rateFigureNone} />;
  return (
    <Figure
      label={r.rateFigure(name)}
      value={`${rate.percentage} %`}
      detail={`${r.rateValue(rate.percentage, rate.count, rate.denominator)} · ${r.targetFigure(targetText(rate.target))}${rate.result ? ` · ${r.result[rate.result]}` : ""}`}
    />
  );
}

/** A rate as a chart position (null: no discharges, a gap). The percentage is the server's. */
function ratePoint(rate: Rate | undefined): number | null {
  return rate ? Number(rate.percentage) : null;
}

function Charts({ trend }: { trend: Trend }) {
  const months = trend.months.map((m) => formatMonthShort(m.month));
  const unfinished = trend.months.map((m) => !m.month_complete);
  const rate = (name: "recovered" | "died" | "defaulter") => ({
    values: trend.months.map((m) => ratePoint(m.rates?.[name])),
    labels: trend.months.map((m) => {
      const value = m.rates?.[name];
      return value ? r.rateValue(value.percentage, value.count, value.denominator) : r.noDischarges;
    }),
  });
  const targets = (
    [
      ["recovered", r.seriesRecovered, 0],
      ["died", r.seriesDied, 1],
      ["defaulter", r.seriesDefaulter, 2],
    ] as const
  ).flatMap(([key, name, series]) => {
    const target = trend.targets[key];
    return target ? [{ label: r.targetLine(name, targetText(target)), value: Number(target.value), series }] : [];
  });
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
      <Section>
        <LineChart
          title={r.chartH}
          categories={months}
          unfinished={unfinished}
          series={[{ name: r.inOtpAtEnd, values: trend.months.map((m) => m.h) }]}
          text={chartText(r.chartCount)}
        />
      </Section>
      <Section>
        <BarChart
          title={r.chartAdmissions}
          categories={months}
          unfinished={unfinished}
          series={[
            { name: r.seriesNew, values: trend.months.map((m) => m.new_cases) },
            { name: r.seriesOld, values: trend.months.map((m) => m.old_cases) },
            { name: r.seriesExits, values: trend.months.map((m) => m.g) },
          ]}
          text={chartText(r.chartCount)}
        />
      </Section>
      <Section>
        <LineChart
          title={r.chartRates}
          categories={months}
          unfinished={unfinished}
          percent
          targets={targets}
          series={[
            { name: r.seriesRecovered, ...rate("recovered") },
            { name: r.seriesDied, ...rate("died") },
            { name: r.seriesDefaulter, ...rate("defaulter") },
          ]}
          text={chartText(r.chartPercent)}
        />
        <p className="mt-1 text-sm text-slate-700">{r.gapNote}</p>
      </Section>
      <Section title={r.newCasesOfMonth}>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <CountBars
            title={r.bySex}
            rows={(["male", "female", "not_recorded"] as const).map((key) => ({ label: r.sex[key] ?? key, value: trend.new_cases.by_sex[key] }))}
            text={chartText(r.chartCount, r.bySex)}
          />
          <CountBars
            title={r.byAge}
            rows={(["under_6", "from_6_to_23", "from_24_to_59", "from_60", "not_recorded"] as const).map((key) => ({
              label: r.ageGroups[key] ?? key,
              value: trend.new_cases.by_age_group[key],
            }))}
            text={chartText(r.chartCount, r.byAge)}
          />
          <CountBars
            title={r.byCriteria}
            rows={(["oedema", "muac", "wfh", "none"] as const).map((key) => ({ label: r.criteria[key] ?? key, value: trend.new_cases.criteria[key] }))}
            text={chartText(r.chartCount, r.byCriteria)}
          />
          <CountBars
            title={r.byReferral}
            rows={(["community", "self_referral", "from_other_centre", "from_inpatient", "not_recorded"] as const).map((key) => ({
              label: r.referral[key] ?? key,
              value: trend.new_cases.referral[key],
            }))}
            text={chartText(r.chartCount, r.byReferral)}
          />
        </div>
        <p className="mt-3 text-sm text-slate-800">
          {r.sex.total}: {trend.new_cases.total} · {r.relapsesFigure}: {trend.new_cases.relapses}
        </p>
      </Section>
    </div>
  );
}

type SortKey = "name" | "d" | "g" | "h";

function Places({ report, month }: { report: AnyMonthlyReport; month: string }) {
  const id = useId();
  const [sort, setSort] = useState<SortKey>("name");
  const rows = [...report.rows].sort((one, two) => {
    if (sort === "name") return one.place.name.localeCompare(two.place.name);
    const a = one.totals[sort];
    const b = two.totals[sort];
    return a === b ? one.place.name.localeCompare(two.place.name) : a < b ? 1 : -1;
  });
  return (
    <Section title={`${r.placesTable}: ${r.rows[report.row_level]}`}>
      <div className="mb-2 flex items-center gap-2">
        <label htmlFor={id} className="font-semibold">
          {r.sortBy}
        </label>
        <select id={id} className={`${inputClass} max-w-56`} value={sort} onChange={(event) => setSort(event.target.value as SortKey)}>
          {(Object.keys(r.sortOptions) as SortKey[]).map((key) => (
            <option key={key} value={key}>
              {r.sortOptions[key]}
            </option>
          ))}
        </select>
      </div>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={r.placesTable}>
        <table className="w-full min-w-[40rem] text-left text-sm">
          <caption className="sr-only">{r.placesTable}</caption>
          <thead>
            <tr className="border-b-2 border-slate-400">
              <th scope="col" className="px-2 py-1">
                {r.placeColumn}
              </th>
              <th scope="col" className="px-2 py-1">
                {r.admissions}
              </th>
              <th scope="col" className="px-2 py-1">
                {r.exits}
              </th>
              <th scope="col" className="px-2 py-1">
                {r.rateNames.recovered}
              </th>
              <th scope="col" className="px-2 py-1">
                {r.rateNames.died}
              </th>
              <th scope="col" className="px-2 py-1">
                {r.rateNames.defaulter}
              </th>
              <th scope="col" className="px-2 py-1">
                {r.atEnd}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.place.id} className="border-b border-slate-200">
                <th scope="row" className="px-2 py-1 font-normal">
                  <Link
                    to={`/app/reports/overview?${new URLSearchParams({ month, place: row.place.id }).toString()}`}
                    className="text-brand-800 underline"
                    aria-label={r.openOverview(row.place.name)}
                  >
                    {row.place.name}
                  </Link>
                </th>
                <td className="px-2 py-1 tabular-nums">{row.totals.d}</td>
                <td className="px-2 py-1 tabular-nums">{row.totals.g}</td>
                {(["recovered", "died", "defaulter"] as const).map((name) => {
                  const rate = row.totals.rates?.[name];
                  return (
                    <td key={name} className="px-2 py-1 tabular-nums">
                      {rate ? r.rateValue(rate.percentage, rate.count, rate.denominator) : r.noDischarges}
                    </td>
                  );
                })}
                <td className="px-2 py-1 tabular-nums">{row.totals.h}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function OverviewBody({ report, trend }: { report: AnyMonthlyReport; trend: Trend }) {
  const totals = report.totals;
  // One plain sentence for a place with no records in these months, not empty charts.
  const empty = trend.months.every((m) => m.a === 0 && m.d === 0);
  return (
    <div className="flex flex-col gap-4">
      <Section>
        <ReportHeading report={report} />
      </Section>
      {empty ? (
        <Alert tone="neutral" title={r.noRecordsOverview} />
      ) : (
        <>
          <section aria-label={r.figures} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Figure label={r.inOtpAtEnd} value={String(totals.h)} />
            <Figure label={r.newCases} value={String(report.new_cases_by_sex.total)} />
            <Figure label={r.allExits} value={String(totals.g)} />
            <RateFigure name={r.rateNames.recovered ?? ""} rate={totals.rates?.recovered} />
            <RateFigure name={r.rateNames.died ?? ""} rate={totals.rates?.died} />
            <RateFigure name={r.rateNames.defaulter ?? ""} rate={totals.rates?.defaulter} />
          </section>
          <Charts trend={trend} />
          {report.rows.length > 0 ? <Places report={report} month={report.month} /> : null}
        </>
      )}
    </div>
  );
}

export function OverviewPage() {
  const choice = useReportChoice();
  const report = useMonthly(choice.month, choice.place);
  const trend = useTrend(choice.month, choice.place);
  const both = {
    isPending: report.isPending || trend.isPending,
    isError: report.isError || trend.isError,
    refetch: () => {
      void report.refetch();
      void trend.refetch();
    },
  };
  return (
    <>
      <PageHeader title={r.overviewTitle} />
      <div className="flex flex-col gap-4">
        <ReportTabs current="overview" query={choice.query()} />
        <ReportControls month={choice.month} place={choice.place} onChange={choice.choose} />
        <ReportState query={both}>{report.data && trend.data ? <OverviewBody report={report.data} trend={trend.data} /> : null}</ReportState>
      </div>
    </>
  );
}
