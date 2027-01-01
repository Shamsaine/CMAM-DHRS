import { isAfterUtcToday, isIsoDate } from "../../lib/dates";
import { mmToCm, parseDecimal } from "../../lib/decimals";
import { parseMuacMm } from "../../lib/muac";
import { t } from "../../text/en";

// Form checks only: required, whole number, decimals, length, date not in the future.
// No clinical range, no threshold, no "this looks wrong".
export const rules = {
  integer: (v: string) => v.trim() === "" || /^\d+$/.test(v.trim()) || t.errors.field.wholeNumber,
  decimal: (places: number) => (v: string) => {
    const parsed = parseDecimal(v, places);
    if (parsed === null || parsed.ok) return true;
    return parsed.reason === "decimals" ? t.errors.field.decimals(places) : t.errors.field.number;
  },
  muac: (v: string) => {
    const parsed = parseMuacMm(v);
    return parsed === null || parsed.ok || t.errors.field.muacMm;
  },
  pastDate: (required: boolean) => (v: string) => {
    if (!v) return !required || t.errors.field.date;
    if (!isIsoDate(v)) return t.errors.field.date;
    return !isAfterUtcToday(v) || t.errors.field.futureDate;
  },
};

/** What the user typed, read back: "6,4" shows "Read as 6.4"; MUAC shows the cm value. */
export function decimalReading(value: string, places: number): string | undefined {
  const parsed = parseDecimal(value, places);
  return parsed?.ok && parsed.usedComma ? t.forms.commaShown(parsed.value) : undefined;
}

export function muacReading(value: string): string | undefined {
  const parsed = parseMuacMm(value);
  return parsed?.ok ? t.forms.cm(mmToCm(parsed.value)) : undefined;
}

