// P54: medicines whose record discloses HIV status. The server leaves them out for a caller who may
// not see HIV status; the app also keeps them out of the general list and shows them only in their
// own closed section. The API does not mark these values, so the codes are mirrored here
// (listed under "Backend gaps" in the Stage 19 report).
export const HIV_MEDICATION_CODES: ReadonlySet<string> = new Set(["art", "cotrimoxazole_prophylaxis"]);

export function isHivMedication(code: string | null | undefined): boolean {
  return Boolean(code && HIV_MEDICATION_CODES.has(code));
}

/** The drug name is recorded only for the "other" medicine (server rule, mirrored for the form). */
export const OTHER_MEDICATION = "other";
