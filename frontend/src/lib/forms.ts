// Turning form values into request values. A blank stays blank: it becomes null (or is left out of
// a correction), never 0, "no" or "normal".
import { parseDecimal } from "./decimals";
import { parseMuacMm } from "./muac";

export type TriState = "yes" | "no" | "";

export function text(value: string | undefined | null): string | null {
  const trimmed = (value ?? "").trim();
  return trimmed === "" ? null : trimmed;
}

export function integer(value: string | undefined | null): number | null {
  const trimmed = (value ?? "").trim();
  if (trimmed === "") return null;
  if (!/^\d+$/.test(trimmed)) throw new Error("not a whole number");
  return Number(trimmed);
}

export function decimal(value: string | undefined | null, maxDecimals: number): string | null {
  const result = parseDecimal(value ?? "", maxDecimals);
  if (result === null) return null;
  if (!result.ok) throw new Error("not a decimal");
  return result.value;
}

export function muac(value: string | undefined | null): number | null {
  const result = parseMuacMm(value ?? "");
  if (result === null) return null;
  if (!result.ok) throw new Error("not millimetres");
  return result.value;
}

export function triState(value: TriState | undefined): boolean | null {
  if (value === "yes") return true;
  if (value === "no") return false;
  return null;
}

export function fromTriState(value: boolean | null | undefined): TriState {
  if (value === true) return "yes";
  if (value === false) return "no";
  return "";
}

export function choice(value: string | undefined | null): string | null {
  return value ? value : null;
}

/**
 * A correction (PATCH): only the fields whose request value differs from the current record,
 * plus the exact version string. Absent means "unchanged"; null means "clear".
 */
export function changedFields<T extends Record<string, unknown>>(
  next: T,
  current: Partial<Record<keyof T, unknown>>,
): Partial<T> {
  const out: Partial<T> = {};
  for (const key of Object.keys(next) as (keyof T)[]) {
    if (!sameValue(next[key], current[key])) out[key] = next[key];
  }
  return out;
}

function sameValue(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a === undefined || b === undefined) return false;
  return JSON.stringify(a) === JSON.stringify(b);
}
