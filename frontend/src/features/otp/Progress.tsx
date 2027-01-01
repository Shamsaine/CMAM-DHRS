import { displayDecimal, mmToCm } from "../../lib/decimals";
import { formatDate } from "../../lib/dates";
import { t } from "../../text/en";
import type { AdmissionDetail, Visit } from "./api";

interface Point {
  label: string;
  value: string | null;
}

/**
 * A plain line chart. A missing value is a gap, never zero. No target line, no forecast.
 * Numbers are turned into positions on the screen only; the table carries the exact values.
 */
function LineChart({ title, unit, points, markFirst }: { title: string; unit: string; points: Point[]; markFirst?: string }) {
  const known = points.map((point) => (point.value === null ? null : Number(point.value)));
  const values = known.filter((value): value is number => value !== null && Number.isFinite(value));
  if (values.length === 0) return null;
  const width = 320;
  const height = 140;
  const pad = { left: 44, right: 12, top: 12, bottom: 28 };
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const x = (i: number) => pad.left + (points.length === 1 ? 0 : (i * (width - pad.left - pad.right)) / (points.length - 1));
  const y = (v: number) => pad.top + (height - pad.top - pad.bottom) * (1 - (v - min) / span);
  const segments: string[] = [];
  let current = "";
  known.forEach((value, i) => {
    if (value === null || !Number.isFinite(value)) {
      if (current) segments.push(current);
      current = "";
      return;
    }
    current += `${current ? "L" : "M"}${x(i).toFixed(1)},${y(value).toFixed(1)} `;
  });
  if (current) segments.push(current);
  return (
    <figure className="min-w-0">
      <figcaption className="text-sm font-semibold">
        {title} ({unit})
      </figcaption>
      <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full max-w-md" role="img" aria-label={`${title}: ${t.otp.chartGap}`}>
        <line x1={pad.left} y1={height - pad.bottom} x2={width - pad.right} y2={height - pad.bottom} stroke="#94a3b8" />
        <line x1={pad.left} y1={pad.top} x2={pad.left} y2={height - pad.bottom} stroke="#94a3b8" />
        <text x={pad.left - 6} y={y(max) + 4} textAnchor="end" fontSize="11" fill="#334155">
          {String(max)}
        </text>
        <text x={pad.left - 6} y={y(min) + 4} textAnchor="end" fontSize="11" fill="#334155">
          {String(min)}
        </text>
        {segments.map((d, i) => (
          <path key={i} d={d} fill="none" stroke="#0f766e" strokeWidth="2" />
        ))}
        {known.map((value, i) =>
          value === null || !Number.isFinite(value) ? null : <circle key={i} cx={x(i)} cy={y(value)} r={3} fill="#0f766e" />,
        )}
        {markFirst && known[0] !== null && known[0] !== undefined ? (
          <text x={x(0) + 6} y={y(known[0]) - 6} fontSize="11" fill="#1e40af">
            {markFirst}
          </text>
        ) : null}
        {points.map((point, i) =>
          i === 0 || i === points.length - 1 ? (
            <text key={i} x={x(i)} y={height - 8} textAnchor={i === 0 ? "start" : "end"} fontSize="11" fill="#334155">
              {point.label}
            </text>
          ) : null,
        )}
      </svg>
    </figure>
  );
}

export function Progress({ admission, visits }: { admission: AdmissionDetail; visits: Visit[] }) {
  const rows = [
    {
      key: "admission",
      label: t.otp.admitted,
      date: admission.admission_date,
      weight: admission.weight_kg,
      muac: admission.muac_mm,
      height: admission.height_length_cm,
      oedema: admission.bilateral_pitting_oedema?.label ?? null,
      outcome: null as string | null,
    },
    ...visits.map((visit) => ({
      key: visit.id,
      label: visit.visit_number ? `${t.otp.visitNumber} ${visit.visit_number}` : t.otp.visitNumber,
      date: visit.visit_date,
      weight: visit.weight_kg,
      muac: visit.muac_mm,
      height: visit.height_length_cm,
      oedema: visit.bilateral_pitting_oedema?.label ?? null,
      outcome: visit.visit_outcome?.label ?? null,
    })),
  ];
  const label = (row: (typeof rows)[number]) => formatDate(row.date);
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <LineChart title={t.otp.weightChart} unit="kg" points={rows.map((row) => ({ label: label(row), value: row.weight }))} markFirst={t.otp.admissionMark} />
        <LineChart title={t.otp.muacChart} unit="mm" points={rows.map((row) => ({ label: label(row), value: row.muac === null ? null : String(row.muac) }))} />
        <LineChart title={t.otp.heightChart} unit="cm" points={rows.map((row) => ({ label: label(row), value: row.height }))} />
      </div>
      <p className="text-sm text-slate-700">{t.otp.chartGap}</p>
      {/* Focusable so that a keyboard user can scroll the table sideways on a phone. */}
      <div className="overflow-x-auto rounded focus-visible:outline-2" tabIndex={0} role="region" aria-label={t.otp.progressTable}>
        <table className="w-full min-w-[32rem] text-left text-sm">
          <caption className="mb-1 text-left font-semibold">{t.otp.progressTable}</caption>
          <thead>
            <tr className="border-b border-slate-300 text-slate-700">
              <th className="py-1 pr-2">{t.otp.date}</th>
              <th className="py-1 pr-2">{t.otp.visitNumber}</th>
              <th className="py-1 pr-2">{t.admission.weight} (kg)</th>
              <th className="py-1 pr-2">{t.admission.muac} (mm)</th>
              <th className="py-1 pr-2">{t.admission.oedema}</th>
              <th className="py-1">{t.otp.outcome}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className="border-b border-slate-200">
                <td className="py-1 pr-2">{formatDate(row.date)}</td>
                <td className="py-1 pr-2">{row.label}</td>
                <td className="py-1 pr-2">{row.weight ? displayDecimal(row.weight) : "–"}</td>
                <td className="py-1 pr-2">{row.muac !== null ? `${row.muac} (${mmToCm(row.muac)} cm)` : "–"}</td>
                <td className="py-1 pr-2">{row.oedema ?? "–"}</td>
                <td className="py-1">{row.outcome ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
