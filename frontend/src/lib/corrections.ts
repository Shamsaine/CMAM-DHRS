// Corrections (PATCH). Only the fields that changed are sent, with the version string exactly as
// the server sent it (microseconds included). On a version conflict nothing is overwritten:
// the user compares their values with the saved ones, field by field.
import type { ApiError } from "../api/errors";
import { changedFields } from "./forms";

export type Versioned = { updated_at: string };
export type RequestValues = Record<string, unknown>;

/** The PATCH body: the changed request values plus expected_updated_at, or null if nothing changed. */
export function correctionBody<T extends RequestValues>(
  next: T,
  current: T,
  updatedAt: string,
): (Partial<T> & { expected_updated_at: string }) | null {
  const changes = changedFields(next, current);
  if (Object.keys(changes).length === 0) return null;
  return { ...changes, expected_updated_at: updatedAt };
}

/** Every record type answers a stale version with a code ending in _VERSION_CONFLICT. */
export function isVersionConflict(error: ApiError | null | undefined): boolean {
  return Boolean(error && error.kind === "conflict" && error.code && /_VERSION_CONFLICT$/.test(error.code));
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}

/** The fields the user changed whose saved value is now different from what the user typed. */
export function conflictingKeys<T extends RequestValues>(mine: Partial<T>, latest: T): (keyof T)[] {
  return (Object.keys(mine) as (keyof T)[]).filter((key) => !same(mine[key], latest[key]));
}

/**
 * After the user chose field by field: the body to send against the latest version.
 * Fields kept as saved are left out; fields kept as typed are sent only when they still differ.
 */
export function resolvedBody<T extends RequestValues>(
  mine: Partial<T>,
  latest: T,
  keepMine: (keyof T)[],
  latestUpdatedAt: string,
): (Partial<T> & { expected_updated_at: string }) | null {
  const conflicts = new Set(conflictingKeys(mine, latest));
  const out: Partial<T> = {};
  for (const key of Object.keys(mine) as (keyof T)[]) {
    if (conflicts.has(key) && !keepMine.includes(key)) continue;
    if (!same(mine[key], latest[key])) out[key] = mine[key];
  }
  if (Object.keys(out).length === 0) return null;
  return { ...out, expected_updated_at: latestUpdatedAt };
}
