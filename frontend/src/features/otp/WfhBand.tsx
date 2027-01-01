import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { displayDecimal, parseDecimal } from "../../lib/decimals";
import { t } from "../../text/en";
import { lookupWfh } from "./api";

function useDebounced<T>(value: T, ms = 400): T {
  const [current, setCurrent] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setCurrent(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return current;
}

/**
 * The band from the printed table, as the server reads it (P51). It is shown beside the
 * measurements only: no z-score is filled in and no criterion is ticked.
 */
export function WfhBand({ sexCode, height, weight }: { sexCode: string | null | undefined; height: string; weight: string }) {
  const heightValue = parseDecimal(height, 2);
  const weightValue = parseDecimal(weight, 3);
  // A value of zero cannot be looked up; checked on the digits, without floating point.
  const ready = heightValue?.ok && weightValue?.ok && /[1-9]/.test(heightValue.value) && /[1-9]/.test(weightValue.value) && !heightValue.value.startsWith("-") && !weightValue.value.startsWith("-");
  const sex = sexCode === "male" || sexCode === "female" ? sexCode : undefined;
  // Debounce a string: a new object on every render would restart the timer for ever.
  const key = useDebounced(ready ? JSON.stringify([sex ?? null, heightValue.value, weightValue.value]) : "");
  const input = key
    ? (([s, h, w]: [("male" | "female") | null, string, string]) => ({ ...(s ? { sex: s } : {}), height_length_cm: h, weight_kg: w }))(
        JSON.parse(key) as [("male" | "female") | null, string, string],
      )
    : null;
  const query = useQuery({
    queryKey: ["wfh", key],
    queryFn: () => lookupWfh(input as NonNullable<typeof input>),
    enabled: input !== null,
    staleTime: Infinity,
  });

  let body;
  if (!ready || input === null) body = <p className="text-slate-700">{t.wfh.enter}</p>;
  else if (query.isPending) body = <p className="text-slate-700">{t.wfh.loading}</p>;
  else if (query.isError) body = <p className="font-semibold text-danger-800">{t.wfh.failed}</p>;
  else {
    const result = query.data;
    body = (
      <div className="flex flex-col gap-1">
        {result.band ? (
          <p className="text-lg font-bold">{t.wfh.band[result.band] ?? result.band}</p>
        ) : (
          <p className="font-semibold">{result.reason ? (t.wfh.reason[result.reason] ?? result.reason) : t.app.notRecorded}</p>
        )}
        {result.rounded_height_cm ? (
          <p className="text-sm text-slate-800">
            {t.wfh.roundedHeight}: {displayDecimal(result.rounded_height_cm)} cm
            {result.position ? ` (${t.wfh.position[result.position] ?? result.position})` : ""}
          </p>
        ) : null}
        {result.below_minus_3_kg || result.below_minus_2_kg || result.median_kg ? (
          <p className="text-sm text-slate-800">
            {t.wfh.columns}:{" "}
            {[
              result.below_minus_3_kg ? `-3 Z ${displayDecimal(result.below_minus_3_kg)} kg` : null,
              result.below_minus_2_kg ? `-2 Z ${displayDecimal(result.below_minus_2_kg)} kg` : null,
              result.median_kg ? `median ${displayDecimal(result.median_kg)} kg` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        ) : null}
        <p className="text-sm text-slate-700">{result.note}</p>
        {result.source_reference ? <p className="text-xs text-slate-600">{result.source_reference}</p> : null}
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-info-700 bg-info-50 p-3" aria-live="polite">
      <p className="text-sm font-semibold text-info-800">{t.wfh.heading}</p>
      {body}
      <p className="mt-1 text-xs text-slate-700">{t.wfh.notFilled}</p>
    </div>
  );
}
