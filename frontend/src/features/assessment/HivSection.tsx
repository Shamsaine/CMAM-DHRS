// P54: HIV fields live only here (and in the HIV medicines section). The section is closed by
// default and exists only for a caller who may see HIV status. Its values never appear in lists,
// summaries, titles or messages.
import type { FieldErrors, FieldValues, UseFormRegister } from "react-hook-form";
import { DataList } from "../../components/Layout";
import { t } from "../../text/en";
import { SpecFields, type FieldSpec } from "../shared/fields";
import { formatDate } from "../../lib/dates";

export const HIV_SPECS: FieldSpec[] = [
  { name: "hiv_test_date", kind: "date", label: t.assessment.hivTestDate },
  { name: "hiv_test_result_code", kind: "choice", label: t.assessment.hivTestResult, set: "ng_otp_hiv_test_result" },
  { name: "on_art", kind: "tri", label: t.assessment.onArt },
  { name: "on_cotrimoxazole_prophylaxis", kind: "tri", label: t.assessment.onCotrimoxazole },
];

export function HivFormSection<V extends FieldValues>({
  register,
  errors,
  values,
}: {
  register: UseFormRegister<V>;
  errors: FieldErrors<V>;
  values: Record<string, string | undefined>;
}) {
  return (
    <details className="rounded-xl border border-slate-300 bg-white p-4">
      <summary className="min-h-11 cursor-pointer py-2 text-lg font-bold">{t.assessment.hivSection}</summary>
      <p className="mb-3 text-sm text-slate-700">{t.assessment.hivNote}</p>
      <SpecFields specs={HIV_SPECS} register={register} errors={errors} values={values} />
    </details>
  );
}

type HivRecord = {
  hiv_test_date?: string | null;
  hiv_test_result?: { label: string } | null;
  on_art?: boolean | null;
  on_cotrimoxazole_prophylaxis?: boolean | null;
};

/** True when the record carries the HIV keys (the server leaves them out otherwise). */
export function hasHivFields(record: object): record is HivRecord {
  return "on_art" in record;
}

function yesNo(value: boolean | null | undefined): string {
  return value === true ? t.app.yes : value === false ? t.app.no : "";
}

export function HivViewSection({ record }: { record: HivRecord }) {
  return (
    <details className="rounded-xl border border-slate-300 bg-white p-4">
      <summary className="min-h-11 cursor-pointer py-2 text-lg font-bold">{t.assessment.hivSection}</summary>
      <DataList
        items={[
          { term: t.assessment.hivTestDate, value: formatDate(record.hiv_test_date) },
          { term: t.assessment.hivTestResult, value: record.hiv_test_result?.label ?? "" },
          { term: t.assessment.onArt, value: yesNo(record.on_art) },
          { term: t.assessment.onCotrimoxazole, value: yesNo(record.on_cotrimoxazole_prophylaxis) },
        ]}
      />
    </details>
  );
}
