import type { FieldValues, Path, UseFormSetError } from "react-hook-form";
import type { ApiError } from "../api/errors";
import { t } from "../text/en";

/**
 * A 422 names the location of each refused value (for example ["body", "muac_mm"]) and a type,
 * without a message. Put a plain sentence beside each field the form knows. Returns how many
 * issues found a field.
 */
export function applyServerIssues<T extends FieldValues>(
  error: ApiError,
  setError: UseFormSetError<T>,
  fieldFor: (location: (string | number)[]) => Path<T> | null,
): number {
  let placed = 0;
  for (const issue of error.issues) {
    const field = fieldFor(issue.location);
    if (!field) continue;
    setError(field, { type: "server", message: t.errors.field.serverField });
    placed += 1;
  }
  return placed;
}

/** Default mapping: ["body", "x"] -> "x"; ["body", "primary_caregiver", "x"] -> "primary_caregiver.x". */
export function bodyPath<T extends FieldValues>(location: (string | number)[]): Path<T> | null {
  if (location[0] !== "body" || location.length < 2) return null;
  return location.slice(1).join(".") as Path<T>;
}
