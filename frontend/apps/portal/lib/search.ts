// What the visitor searches for, as the address of `/recherche` holds it (P9).
import { single, withQuery } from "./links";

export const MAX_QUERY = 200;
const MAX_TERM = 100;
const SLUG = /^[a-z0-9][a-z0-9-]{0,99}$/;

/** The values as they were typed; the years are not checked yet. */
export interface Search {
  q: string | undefined;
  org: string | undefined;
  type: string | undefined;
  category: string | undefined;
  from: string | undefined;
  to: string | undefined;
}
export type Problem = "tooLong" | "from" | "to" | "order";

/** Characters as the API counts them. */
const size = (value: string) => [...value].length;

/** The API refuses a longer type or category: neither a link nor a filter can be made of it. */
export const isSearchable = (term: string) => size(term) <= MAX_TERM;

/** Reads the address. A value that no form of the portal writes is ignored. */
export function readSearch(query: Record<string, string | string[] | undefined>): Search {
  const value = (name: string) => single(single(query[name])?.trim());
  const term = (name: string) => {
    const found = value(name);
    return found !== undefined && isSearchable(found) ? found : undefined;
  };
  const org = value("org");
  return {
    q: value("q"),
    org: org !== undefined && SLUG.test(org) ? org : undefined,
    type: term("type"),
    category: term("category"),
    from: value("from"),
    to: value("to"),
  };
}

const isYear = (value: string) => /^\d{1,4}$/.test(value) && Number(value) > 0;

/** What the visitor must correct before anything is asked to the API. */
export function problemOf({ q, from, to }: Search): Problem | null {
  if (q !== undefined && size(q) > MAX_QUERY) return "tooLong";
  if (from !== undefined && !isYear(from)) return "from";
  if (to !== undefined && !isYear(to)) return "to";
  if (from !== undefined && to !== undefined && Number(from) > Number(to)) return "order";
  return null;
}

/** The first and the last day of the period, for the API. */
export const firstDay = (year: string | undefined) => year && `${year.padStart(4, "0")}-01-01`;
export const lastDay = (year: string | undefined) => year && `${year.padStart(4, "0")}-12-31`;

export const hasFilter = ({ org, type, category, from, to }: Search) =>
  [org, type, category, from, to].some((value) => value !== undefined);

export const searchPath = (search: Partial<Search>, cursor?: string) =>
  withQuery("/recherche", {
    q: search.q,
    org: search.org,
    type: search.type,
    category: search.category,
    from: search.from,
    to: search.to,
    cursor,
  });
