// A one-time message for the next page (for example "The visit is saved"). Kept in memory only:
// not in the URL, the history state or browser storage.
type Flash = { kind: "visit_saved"; admissionId: string; outcomeCode: string | null };

let pending: Flash | null = null;

export function setFlash(flash: Flash): void {
  pending = flash;
}

/** Reads the message without removing it (StrictMode may run an initialiser twice). */
export function peekFlash(admissionId: string): Flash | null {
  return pending && pending.admissionId === admissionId ? pending : null;
}

export function clearFlash(flash: Flash | null): void {
  if (flash && pending === flash) pending = null;
}
