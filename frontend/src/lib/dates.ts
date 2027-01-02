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

const longParts = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

/** A calendar date in words, for example "Tuesday 5 January 2027". Empty for a date that is not real. */
export function formatDateLong(value: string | null | undefined): string {
  if (!value || !isIsoDate(value)) return "";
  const parts = Object.fromEntries(
    longParts.formatToParts(new Date(`${value}T00:00:00Z`)).map((part) => [part.type, part.value]),
  );
  return `${parts.weekday} ${parts.day} ${parts.month} ${parts.year}`;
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

/** A calendar month as the report API takes it: "YYYY-MM". */
export function isMonthCode(value: string | null | undefined): value is string {
  return typeof value === "string" && /^\d{4}-(0[1-9]|1[0-2])$/.test(value);
}

/** The month "count" months after (or before, when negative) the given one. Calendar only. */
export function shiftMonth(code: string, count: number): string {
  const [year, month] = code.split("-").map(Number) as [number, number];
  const date = new Date(Date.UTC(year, month - 1 + count, 1));
  return date.toISOString().slice(0, 7);
}

/** This month, by the UTC date, as the server counts it. */
export function currentMonth(): string {
  return utcToday().slice(0, 7);
}

/** The last month that has ended: the first month a report shows. */
export function lastCompleteMonth(): string {
  return shiftMonth(currentMonth(), -1);
}

/** "March 2025". */
export function formatMonth(code: string): string {
  if (!isMonthCode(code)) return "";
  return new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${code}-01T00:00:00Z`));
}

/** "Mar 2025", for chart labels. */
export function formatMonthShort(code: string): string {
  if (!isMonthCode(code)) return "";
  return new Intl.DateTimeFormat("en-GB", { month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${code}-01T00:00:00Z`));
}
