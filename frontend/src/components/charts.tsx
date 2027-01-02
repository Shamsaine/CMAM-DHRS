// Own SVG charts (no chart library). They turn the server's numbers into positions on the screen
// only: every chart has a title, labelled axes with units, a legend or direct labels and a
// "Show as table" with the same numbers. Series differ by dash, marker shape or fill pattern as
// well as colour (palette checked for colour-vision deficiency: 3:1 on white). A missing value is
// a gap, never 0. An unfinished month is marked.
import { useId, useState, type ReactNode } from "react";

export const SERIES = [
  { color: "#0d9488", dash: "", marker: "circle", pattern: "solid" },
  { color: "#1d4ed8", dash: "6 4", marker: "square", pattern: "hatch" },
  { color: "#c2410c", dash: "2 3", marker: "triangle", pattern: "dots" },
] as const;

const INK = "#334155";
const GRID = "#e2e8f0";
const AXIS = "#94a3b8";

export interface Series {
  name: string;
  /** null is a gap. */
  values: (number | null)[];
  /** What the table shows for each value, when it is not the plain number. */
  labels?: string[];
}

export interface ChartText {
  showTable: string;
  unfinished: string;
  yLabel: string;
  xLabel: string;
  category: string;
}

/** Whole-number ticks from 0 to a round maximum. */
function countTicks(max: number): number[] {
  const top = Math.max(1, max);
  const rough = top / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough) ?? power * 10;
  const whole = Math.max(1, Math.round(step));
  const ticks: number[] = [];
  for (let v = 0; v < top + whole; v += whole) {
    ticks.push(v);
    if (v >= top) break;
  }
  return ticks;
}

function Marker({ kind, x, y, color }: { kind: string; x: number; y: number; color: string }) {
  if (kind === "square") return <rect x={x - 4} y={y - 4} width={8} height={8} fill={color} stroke="#fff" strokeWidth={2} />;
  if (kind === "triangle") return <path d={`M${x},${y - 5} L${x + 5},${y + 4} L${x - 5},${y + 4} Z`} fill={color} stroke="#fff" strokeWidth={2} />;
  return <circle cx={x} cy={y} r={4} fill={color} stroke="#fff" strokeWidth={2} />;
}

function Patterns({ id }: { id: string }) {
  return (
    <defs>
      {SERIES.map((style, i) => (
        <pattern key={i} id={`${id}-p${i}`} width={6} height={6} patternUnits="userSpaceOnUse" patternTransform={style.pattern === "hatch" ? "rotate(45)" : undefined}>
          <rect width={6} height={6} fill={style.pattern === "solid" ? style.color : "#fff"} />
          {style.pattern === "hatch" ? <rect width={3} height={6} fill={style.color} /> : null}
          {style.pattern === "dots" ? <circle cx={3} cy={3} r={2} fill={style.color} /> : null}
        </pattern>
      ))}
    </defs>
  );
}

function Legend({ series, kind }: { series: Series[]; kind: "line" | "bar" }) {
  if (series.length < 2) return null;
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-800">
      {series.map((item, i) => {
        const style = SERIES[i % SERIES.length] ?? SERIES[0];
        return (
          <li key={item.name} className="flex items-center gap-2">
            <svg width={28} height={12} aria-hidden="true">
              {kind === "line" ? (
                <>
                  <line x1={0} y1={6} x2={28} y2={6} stroke={style.color} strokeWidth={2} strokeDasharray={style.dash} />
                  <Marker kind={style.marker} x={14} y={6} color={style.color} />
                </>
              ) : (
                <rect x={6} y={0} width={16} height={12} fill={style.color} opacity={style.pattern === "solid" ? 1 : 0.9} stroke={style.color} />
              )}
            </svg>
            {item.name}
          </li>
        );
      })}
    </ul>
  );
}

function DataTable({ title, categories, series, text }: { title: string; categories: string[]; series: Series[]; text: ChartText }) {
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-sm font-semibold text-brand-800">{text.showTable}</summary>
      <div className="mt-2 overflow-x-auto" tabIndex={0} role="region" aria-label={title}>
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr className="border-b border-slate-300">
              <th scope="col" className="py-1 pr-3">
                {text.category}
              </th>
              {series.map((item) => (
                <th key={item.name} scope="col" className="py-1 pr-3">
                  {item.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {categories.map((category, i) => (
              <tr key={category} className="border-b border-slate-200">
                <th scope="row" className="py-1 pr-3 font-normal">
                  {category}
                </th>
                {series.map((item) => (
                  <td key={item.name} className="py-1 pr-3 tabular-nums">
                    {item.labels?.[i] ?? (item.values[i] === null ? "–" : String(item.values[i]))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Frame({ title, children }: { title: string; children: ReactNode }) {
  return (
    <figure className="min-w-0">
      <figcaption className="mb-1 font-semibold text-slate-900">{title}</figcaption>
      {children}
    </figure>
  );
}

const W = 640;
const H = 260;
const PAD = { left: 56, right: 16, top: 16, bottom: 56 };

/** Months along the bottom, a value up the side. ``percent`` fixes the axis at 0-100 %. */
export function LineChart({
  title,
  categories,
  series,
  unfinished,
  percent = false,
  targets = [],
  text,
}: {
  title: string;
  categories: string[];
  series: Series[];
  unfinished: boolean[];
  percent?: boolean;
  targets?: { label: string; value: number; series: number }[];
  text: ChartText;
}) {
  const id = useId();
  const [hover, setHover] = useState<number | null>(null);
  const all = series.flatMap((item) => item.values.filter((v): v is number => v !== null));
  const ticks = percent ? [0, 25, 50, 75, 100] : countTicks(all.length ? Math.max(...all) : 0);
  const top = ticks[ticks.length - 1] ?? 1;
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const step = categories.length > 1 ? plotW / (categories.length - 1) : 0;
  const x = (i: number) => PAD.left + (categories.length > 1 ? i * step : plotW / 2);
  const y = (v: number) => PAD.top + plotH * (1 - v / top);
  return (
    <Frame title={title}>
      <Legend series={series} kind="line" />
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={title} onMouseLeave={() => setHover(null)}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(tick)} y2={y(tick)} stroke={GRID} />
            <text x={PAD.left - 6} y={y(tick) + 4} textAnchor="end" fontSize={11} fill={INK}>
              {percent ? `${tick} %` : tick}
            </text>
          </g>
        ))}
        <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} stroke={AXIS} />
        <text x={14} y={PAD.top + plotH / 2} fontSize={11} fill={INK} textAnchor="middle" transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}>
          {text.yLabel}
        </text>
        <text x={PAD.left + plotW / 2} y={H - 4} fontSize={11} fill={INK} textAnchor="middle">
          {text.xLabel}
        </text>
        {categories.map((category, i) => (
          <g key={category}>
            {unfinished[i] ? <rect x={x(i) - step / 2} y={PAD.top} width={Math.max(step, 16)} height={plotH} fill="#f1f5f9" /> : null}
            <text x={x(i)} y={H - PAD.bottom + 16} fontSize={10} fill={INK} textAnchor="end" transform={`rotate(-35 ${x(i)} ${H - PAD.bottom + 16})`}>
              {category}
              {unfinished[i] ? ` (${text.unfinished})` : ""}
            </text>
          </g>
        ))}
        {targets.map((target) => {
          const style = SERIES[target.series % SERIES.length] ?? SERIES[0];
          return (
            <g key={target.label}>
              <line x1={PAD.left} x2={W - PAD.right} y1={y(target.value)} y2={y(target.value)} stroke={style.color} strokeWidth={1} strokeDasharray="1 3" />
              <text x={W - PAD.right} y={y(target.value) - 4} fontSize={10} fill={INK} textAnchor="end">
                {target.label}
              </text>
            </g>
          );
        })}
        {series.map((item, s) => {
          const style = SERIES[s % SERIES.length] ?? SERIES[0];
          const parts: string[] = [];
          let current = "";
          item.values.forEach((v, i) => {
            if (v === null) {
              if (current) parts.push(current);
              current = "";
              return;
            }
            current += `${current ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
          });
          if (current) parts.push(current);
          return (
            <g key={item.name}>
              {parts.map((d, i) => (
                <path key={i} d={d} fill="none" stroke={style.color} strokeWidth={2} strokeDasharray={style.dash} />
              ))}
              {item.values.map((v, i) => (v === null ? null : <Marker key={i} kind={style.marker} x={x(i)} y={y(v)} color={style.color} />))}
            </g>
          );
        })}
        {hover !== null ? <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + plotH} stroke={AXIS} /> : null}
        {categories.map((category, i) => (
          <rect key={category} x={x(i) - Math.max(step, 16) / 2} y={PAD.top} width={Math.max(step, 16)} height={plotH} fill="transparent" onMouseEnter={() => setHover(i)}>
            <title>{`${category}: ${series.map((item) => `${item.name} ${item.labels?.[i] ?? (item.values[i] === null ? "–" : item.values[i])}`).join("; ")}`}</title>
          </rect>
        ))}
      </svg>
      <DataTable title={title} categories={categories} series={series} text={text} />
      <span className="sr-only" id={id} />
    </Frame>
  );
}

/** Grouped bars (never stacked: the chart adds nothing up). */
export function BarChart({ title, categories, series, unfinished, text }: { title: string; categories: string[]; series: Series[]; unfinished: boolean[]; text: ChartText }) {
  const id = useId().replace(/:/g, "");
  const all = series.flatMap((item) => item.values.filter((v): v is number => v !== null));
  const ticks = countTicks(all.length ? Math.max(...all) : 0);
  const top = ticks[ticks.length - 1] ?? 1;
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const band = plotW / Math.max(1, categories.length);
  const barW = Math.max(2, (band - 6) / Math.max(1, series.length) - 2);
  const y = (v: number) => PAD.top + plotH * (1 - v / top);
  return (
    <Frame title={title}>
      <Legend series={series} kind="bar" />
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={title}>
        <Patterns id={id} />
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(tick)} y2={y(tick)} stroke={GRID} />
            <text x={PAD.left - 6} y={y(tick) + 4} textAnchor="end" fontSize={11} fill={INK}>
              {tick}
            </text>
          </g>
        ))}
        <text x={14} y={PAD.top + plotH / 2} fontSize={11} fill={INK} textAnchor="middle" transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}>
          {text.yLabel}
        </text>
        <text x={PAD.left + plotW / 2} y={H - 4} fontSize={11} fill={INK} textAnchor="middle">
          {text.xLabel}
        </text>
        {categories.map((category, i) => {
          const left = PAD.left + i * band;
          return (
            <g key={category}>
              {unfinished[i] ? <rect x={left} y={PAD.top} width={band} height={plotH} fill="#f1f5f9" /> : null}
              {series.map((item, s) => {
                const v = item.values[i];
                if (v === null || v === undefined) return null;
                const style = SERIES[s % SERIES.length] ?? SERIES[0];
                return (
                  <rect key={item.name} x={left + 3 + s * (barW + 2)} y={y(v)} width={barW} height={Math.max(0, y(0) - y(v))} fill={`url(#${id}-p${s})`} stroke={style.color}>
                    <title>{`${category}: ${item.name} ${v}`}</title>
                  </rect>
                );
              })}
              <text x={left + band / 2} y={H - PAD.bottom + 16} fontSize={10} fill={INK} textAnchor="end" transform={`rotate(-35 ${left + band / 2} ${H - PAD.bottom + 16})`}>
                {category}
                {unfinished[i] ? ` (${text.unfinished})` : ""}
              </text>
            </g>
          );
        })}
        <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} stroke={AXIS} />
      </svg>
      <DataTable title={title} categories={categories} series={series} text={text} />
    </Frame>
  );
}

/** One series as horizontal bars with the count written beside each bar. */
export function CountBars({ title, rows, text }: { title: string; rows: { label: string; value: number }[]; text: ChartText }) {
  const max = Math.max(0, ...rows.map((row) => row.value));
  const ticks = countTicks(max);
  const top = ticks[ticks.length - 1] ?? 1;
  return (
    <Frame title={title}>
      <ul className="flex flex-col gap-1" aria-label={title}>
        {rows.map((row) => (
          <li key={row.label} className="grid grid-cols-[minmax(7rem,40%)_1fr] items-center gap-2 text-sm">
            <span className="text-slate-800">{row.label}</span>
            <span className="flex items-center gap-2">
              <span className="h-3 rounded-r bg-[#0d9488]" style={{ width: `${(row.value / top) * 80}%` }} aria-hidden="true" />
              <span className="tabular-nums text-slate-900">{row.value}</span>
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-slate-700">{text.yLabel}</p>
      <DataTable title={title} categories={rows.map((row) => row.label)} series={[{ name: text.yLabel, values: rows.map((row) => row.value) }]} text={text} />
    </Frame>
  );
}
