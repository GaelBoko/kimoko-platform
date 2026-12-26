import { fill, language, messages } from "../app/i18n";
import type { DateRange } from "./api";

// Dates come without a time, or in UTC: they are written in UTC, the same for every visitor.
const format = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat(language, { ...options, timeZone: "UTC" });
const DAY = format({ day: "numeric", month: "long", year: "numeric" });
const MONTH = format({ month: "long", year: "numeric" });
const FOLIO_DAY = format({ day: "2-digit" });
const FOLIO_MONTH = format({ month: "short", year: "numeric" });

function period(value: string, precision: string | null): string {
  if (precision === "day") return DAY.format(new Date(value));
  if (precision === "month") return MONTH.format(new Date(value));
  const year = value.slice(0, 4);
  if (precision !== "decade") return year; // unknown precision: claim no more than the year
  return fill(messages.portal.dates.decade, { year: `${year.slice(0, 3)}0` });
}

/** The period of a document at its own precision ("1958 – 1962"), `null` when undated. */
export function documentDate({ start, end, precision }: DateRange): string | null {
  const first = start ?? end;
  if (first === null) return null;
  const from = period(first, precision);
  const to = period(end ?? first, precision);
  return from === to ? from : fill(messages.portal.dates.range, { start: from, end: to });
}

export function documentYear({ start, end }: DateRange): string | null {
  return (start ?? end)?.slice(0, 4) ?? null;
}

/** A moment, as a day in full ("23 novembre 2026"). */
export const fullDay = (value: string) => DAY.format(new Date(value));

/** The date of publication, as the margin of the register shows it. */
export function folioDate(value: string): { day: string; month: string } {
  const date = new Date(value);
  return { day: FOLIO_DAY.format(date), month: FOLIO_MONTH.format(date) };
}
