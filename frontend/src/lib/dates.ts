// The server's "today" is the UTC date. Between 00:00 and 01:00 in Nigeria (UTC+1) the local date
// is already tomorrow, and the server would refuse it as a future date. Date fields therefore use
// the UTC date as their default and maximum. Timestamps are shown in Africa/Lagos.

export const LAGOS = "Africa/Lagos";

/** The UTC calendar date, as YYYY-MM-DD. */
export function utcToday(now: Date = new Date()): string {
  return now.toISOString().slice(0, 10);
}

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

export function isIsoDate(value: string): boolean {
  const match = ISO_DATE.exec(value);
  if (!match) return false;
  const [, y, m, d] = match;
  const date = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  return date.toISOString().slice(0, 10) === value;
}

/** True when an ISO date lies after the UTC today. Plain string comparison is exact for ISO dates. */
export function isAfterUtcToday(value: string, now: Date = new Date()): boolean {
  return value > utcToday(now);
}

const dateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** A calendar date (no time zone), for example "3 Jan 2027". */
export function formatDate(value: string | null | undefined): string {
  if (!value) return "";
  if (!isIsoDate(value)) return value;
  return dateFormat.format(new Date(`${value}T00:00:00Z`));
}

const timestampFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: LAGOS,
});

/** A timestamp from the server, shown in Lagos time. */
export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return timestampFormat.format(date);
}
