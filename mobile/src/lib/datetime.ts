/**
 * Server datetime parsing.
 *
 * The API persists datetimes in naive UTC columns and serialises them without
 * a timezone offset (e.g. "2026-10-24T07:00:00"). `new Date(...)` treats such
 * strings as device-LOCAL time, shifting every rendered time by the local
 * offset (an hour in BST). parseServerDate pins naive date-time strings to
 * UTC; strings that already carry `Z` or an explicit offset pass through
 * unchanged, as do date-only strings ("2026-10-24", which JS already parses
 * as UTC midnight).
 */

const TIME_COMPONENT = /T\d{2}:\d{2}/;
const UTC_OFFSET = /(Z|[+-]\d{2}:?\d{2})$/i;

/**
 * Parse a server datetime string, treating naive date-times as UTC.
 * Returns null for missing or unparseable input.
 */
export function parseServerDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const source =
    TIME_COMPONENT.test(trimmed) && !UTC_OFFSET.test(trimmed) ? `${trimmed}Z` : trimmed;
  const date = new Date(source);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** Local (not UTC) calendar date "YYYY-MM-DD", so entries bucket into the day the user sees. */
export function toLocalIsoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** ISO-8601 week number and week-year, including New Year boundary weeks. */
export function isoWeekInfo(value: Date): { week: number; year: number } {
  const date = new Date(Date.UTC(value.getFullYear(), value.getMonth(), value.getDate()));
  const weekday = (date.getUTCDay() + 6) % 7;
  date.setUTCDate(date.getUTCDate() - weekday + 3);
  const year = date.getUTCFullYear();
  const firstThursday = new Date(Date.UTC(year, 0, 4));
  const firstWeekday = (firstThursday.getUTCDay() + 6) % 7;
  firstThursday.setUTCDate(firstThursday.getUTCDate() - firstWeekday + 3);
  return {
    week: 1 + Math.round((date.getTime() - firstThursday.getTime()) / (7 * 24 * 60 * 60 * 1000)),
    year,
  };
}

/**
 * Availability slots are tenant wall-clock datetimes ("2027-01-04T08:00:00",
 * the working-day start in Europe/London), NOT UTC instants. Parsing them
 * through parseServerDate pins them to UTC and re-renders in device-local
 * time, which shifted the first free slot to 00:00 on a UTC-8 simulator and
 * would show 09:00 in BST. Extract the wall-clock parts verbatim instead.
 */
export function wallClockSlotParts(
  slot: string | null | undefined
): { date: string; time: string } | null {
  if (!slot) return null;
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(slot.trim());
  return match ? { date: match[1], time: match[2] } : null;
}
