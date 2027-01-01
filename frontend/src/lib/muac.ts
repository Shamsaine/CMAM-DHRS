// MUAC is typed in whole millimetres (P50). A decimal such as "11.4" is refused, never converted.

export type MuacParse = { ok: true; value: number } | { ok: false };

export function parseMuacMm(input: string): MuacParse | null {
  const trimmed = input.trim();
  if (trimmed === "") return null;
  if (!/^\d+$/.test(trimmed)) return { ok: false };
  const value = Number(trimmed);
  if (!Number.isSafeInteger(value)) return { ok: false };
  return { ok: true, value };
}
