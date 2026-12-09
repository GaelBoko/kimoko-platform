// Date of a page: a precision, then a start and an optional end (DOMAIN_MODEL.md §6.1). The
// form is typed at the precision (a day, a month, a year, a decade); the API stores dates: the
// first day of the start period and the last day of the end period, as in the `DateInfo` example
// of API_SPECIFICATION.md §7.
import type { components } from "@kimoko/api-private";

export type PageDate = components["schemas"]["PageDateModel"];
export type Precision = PageDate["precision"];

export const PRECISIONS: Precision[] = ["undated", "day", "month", "year", "decade"];

export interface DateValues {
  precision: Precision;
  start: string;
  end: string;
}

/** Input pattern of a period at each precision. */
export const PERIOD_PATTERN: Record<Exclude<Precision, "undated">, string> = {
  day: "\\d{4}-\\d{2}-\\d{2}",
  month: "\\d{4}-\\d{2}",
  year: "\\d{4}",
  decade: "\\d{4}",
};

const LENGTH = { day: 10, month: 7, year: 4, decade: 4, undated: 0 } as const;

export function dateValues(date: PageDate): DateValues {
  const cut = (value: string | null | undefined) => (value ?? "").slice(0, LENGTH[date.precision]);
  const end = cut(date.end);
  const start = cut(date.start);
  // A decade is named by its first year, whatever the stored end.
  const sameDecade = date.precision === "decade" && Number(end) - Number(start) < 10;
  return { precision: date.precision, start, end: end === start || sameDecade ? "" : end };
}

/** First (or last) day of the period typed, or null when it is not complete. */
function day(value: string, precision: Exclude<Precision, "undated">, last: boolean) {
  if (!new RegExp(`^${PERIOD_PATTERN[precision]}$`).test(value)) return null;
  if (precision === "day") return value;
  const [year = 0, month = 0] = value.split("-").map(Number);
  if (precision === "month") {
    if (month < 1 || month > 12) return null;
    const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
    return `${value}-${last ? days : "01"}`;
  }
  const first = precision === "decade" ? year - (year % 10) : year;
  const final = precision === "decade" ? first + 9 : first;
  return last ? `${final}-12-31` : `${first}-01-01`;
}

/** Body of `date`, or null while the form is incomplete or its end precedes its start. */
export function pageDate({ precision, start, end }: DateValues): PageDate | null {
  if (precision === "undated") return { precision, start: null, end: null };
  const from = day(start, precision, false);
  const to = end === "" ? null : day(end, precision, true);
  if (from === null || (end !== "" && (to === null || to < from))) return null;
  return { precision, start: from, end: to };
}

/** Readable date for lists; null when the page is undated. `decade` words "the 1950s". */
export function formatPageDate(
  date: PageDate,
  language: string,
  decade: (year: string) => string,
): string | null {
  const { precision, start, end } = dateValues(date);
  if (precision === "undated" || start === "") return null;
  const one = (value: string) => {
    if (precision === "year") return value;
    if (precision === "decade") return decade(String(Number(value) - (Number(value) % 10)));
    return new Intl.DateTimeFormat(language, {
      timeZone: "UTC",
      year: "numeric",
      month: "long",
      ...(precision === "day" && { day: "numeric" }),
    }).format(new Date(precision === "month" ? `${value}-01` : value));
  };
  return end === "" ? one(start) : `${one(start)} – ${one(end)}`;
}
