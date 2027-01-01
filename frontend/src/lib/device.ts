// The only things kept on the device: the "Working at" site id (P49) and display choices.
// Never patient data. Every other module is barred from browser storage by the lint rules.

const SITE_KEY = "cmam.workingAt";
export const ALL_SITES = "all";

function store(): Storage | null {
  try {
    // eslint-disable-next-line no-restricted-properties -- the one allowed use (P49)
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The chosen site id, ALL_SITES, or null when nothing was chosen yet. */
export function readWorkingSite(): string | null {
  const value = store()?.getItem(SITE_KEY) ?? null;
  if (value === ALL_SITES || (value && UUID.test(value))) return value;
  return null;
}

export function writeWorkingSite(value: string): void {
  if (value !== ALL_SITES && !UUID.test(value)) throw new Error("Only a location id may be stored");
  store()?.setItem(SITE_KEY, value);
}
