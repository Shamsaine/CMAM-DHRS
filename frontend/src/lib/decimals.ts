// Decimals (weight, height, temperature, z-score) travel as strings. They are never turned into
// floating point numbers: display, checks and differences work on the digits.

const DECIMAL = /^[+-]?\d+(\.\d+)?$/;

export type DecimalParse =
  | { ok: true; value: string; usedComma: boolean }
  | { ok: false; reason: "number" | "decimals" };

/** Reads what the user typed. A comma counts as a decimal point; the form then shows the reading. */
export function parseDecimal(input: string, maxDecimals: number): DecimalParse | null {
  const trimmed = input.trim();
  if (trimmed === "") return null;
  const usedComma = trimmed.includes(",");
  const normalised = trimmed.replace(",", ".");
  if (!DECIMAL.test(normalised) || (normalised.match(/[.]/g) ?? []).length > 1) {
    return { ok: false, reason: "number" };
  }
  const decimals = normalised.split(".")[1]?.length ?? 0;
  if (decimals > maxDecimals) return { ok: false, reason: "decimals" };
  return { ok: true, value: normalised, usedComma };
}

/** "6.400" -> "6.4", "7.000" -> "7". Removes trailing zeros only; never rounds. */
export function displayDecimal(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  if (!DECIMAL.test(value)) return value;
  if (!value.includes(".")) return value;
  return value.replace(/0+$/, "").replace(/\.$/, "");
}

function toScaled(value: string, scale: number): bigint {
  const negative = value.startsWith("-");
  const unsigned = value.replace(/^[+-]/, "");
  const [whole = "0", fraction = ""] = unsigned.split(".");
  const digits = BigInt(whole + fraction.padEnd(scale, "0"));
  return negative ? -digits : digits;
}

/** Exact difference a - b of two decimal strings: "+0.2", "-0.15" or "0". */
export function subtractDecimal(a: string, b: string): string {
  if (!DECIMAL.test(a) || !DECIMAL.test(b)) throw new Error("not a decimal");
  const scale = Math.max(a.split(".")[1]?.length ?? 0, b.split(".")[1]?.length ?? 0);
  const diff = toScaled(a, scale) - toScaled(b, scale);
  if (diff === 0n) return "0";
  const sign = diff < 0n ? "-" : "+";
  const digits = (diff < 0n ? -diff : diff).toString().padStart(scale + 1, "0");
  const unsigned = scale ? `${digits.slice(0, -scale)}.${digits.slice(-scale)}` : digits;
  return sign + displayDecimal(unsigned);
}

/** mm (whole number) to a cm string, by moving the decimal point: 114 -> "11.4". */
export function mmToCm(mm: number): string {
  const text = String(mm);
  if (mm < 10) return displayDecimal(`0.${text}`);
  return displayDecimal(`${text.slice(0, -1)}.${text.slice(-1)}`);
}
