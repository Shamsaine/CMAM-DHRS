import type { UseQueryResult } from "@tanstack/react-query";
import { ErrorState, LoadingState } from "../../components/Feedback";
import type { Guidance } from "./api";

function valueText(value: unknown, unit: string | null): string {
  const text = typeof value === "string" || typeof value === "number" || typeof value === "boolean" ? String(value) : JSON.stringify(value);
  return unit ? `${text} ${unit}` : text;
}

/** Guidance from GET /otp/guidance/...: the server's note and rule values, shown as sent. */
export function GuidancePanel({ title, query }: { title: string; query: UseQueryResult<Guidance> }) {
  return (
    <aside className="rounded-lg border border-info-700 bg-info-50 p-3" aria-label={title}>
      <h3 className="font-semibold text-info-800">{title}</h3>
      {query.isPending ? <LoadingState /> : null}
      {query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data ? (
        <div className="mt-1 flex flex-col gap-2 text-sm">
          <p>{query.data.note}</p>
          {query.data.values.length > 0 ? (
            <ul className="flex flex-col gap-1">
              {query.data.values.map((value) => (
                <li key={value.rule_key}>
                  <span className="font-semibold">{value.rule_key}</span>: {valueText(value.value, value.unit)}
                  {value.notes ? <span className="block">{value.notes}</span> : null}
                  <span className="block text-xs text-slate-700">
                    {value.source_reference} · {value.status}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </aside>
  );
}
