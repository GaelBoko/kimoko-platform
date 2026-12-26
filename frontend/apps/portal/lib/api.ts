// Server-side access to the public API, the only source of the portal (INV-3, ADR 0003).
import { type components, createPublicApiClient } from "@kimoko/api-public";
import { headers } from "next/headers";
import { cache } from "react";

export type { components };
export type PublicationSummary = components["schemas"]["PublicationSummary"];
export type OrganizationBrief = components["schemas"]["OrganizationBrief"];
export type PageSummary = components["schemas"]["PageSummary"];
export type PublicPage = components["schemas"]["PublicPage"];
export type PageBlock = components["schemas"]["PageBlock"];
export type SearchHit = components["schemas"]["SearchHit"];
export type DateRange = components["schemas"]["DateRange"];

export type Failure = "notFound" | "staleList" | "rateLimited" | "unavailable";
export type Outcome<T> = { ok: true; data: T } | { ok: false; failure: Failure };

export const SORTS = ["recent", "title", "date"] as const;
export type Sort = (typeof SORTS)[number];

export const ORDERS = ["number", "chronology"] as const;
export type Order = (typeof ORDERS)[number];

const TIMEOUT_MS = 10_000;
/** Of what a page can be read without. */
const EXTRA_TIMEOUT_MS = 3_000;
const PAGE_SIZE = 20;
/** Pages of a publication: short rows, read in sequence. */
const PAGES_SIZE = 50;
/** The most the API gives at once: the organizations to choose from in a search. */
export const MAX_ORGANIZATIONS = 200;

async function client() {
  // The API counts requests per address (ADR 0074): without the visitor's own address, as set by
  // the proxy, all visitors would share the quota of the portal container (ADR 0078).
  const visitor = (await headers()).get("x-forwarded-for");
  return createPublicApiClient({
    baseUrl: process.env.KIMOKO_PUBLIC_API_URL ?? "http://localhost:8001",
    // Nothing is kept here: a withdrawn publication must disappear at once (ADR 0078).
    cache: "no-store",
    ...(visitor !== null && { headers: { "X-Forwarded-For": visitor } }),
  });
}

const FAILURES: Record<number, Failure> = { 404: "notFound", 400: "staleList", 429: "rateLimited" };

/** The data, or why there is none. The text of the server is never shown. */
async function outcome<T>(request: Promise<{ data?: T; response: Response }>): Promise<Outcome<T>> {
  try {
    const { data, response } = await request;
    if (response.ok && data !== undefined) return { ok: true, data };
    return { ok: false, failure: FAILURES[response.status] ?? "unavailable" };
  } catch {
    return { ok: false, failure: "unavailable" };
  }
}

// Each is read once per request, though both the title and the page need it. `cache` compares its
// arguments one by one: plain values only.
export const listPublications = cache(
  async (
    sort: Sort,
    cursor?: string,
    org?: string,
    type?: string,
    category?: string,
    from?: string,
    to?: string,
  ) => {
    const api = await client();
    return outcome(
      api.GET("/public/v1/publications", {
        params: {
          query: {
            sort,
            limit: PAGE_SIZE,
            ...(cursor !== undefined && { cursor }),
            ...(org !== undefined && { org }),
            ...(type !== undefined && { type }),
            ...(category !== undefined && { category }),
            ...(from !== undefined && { from }),
            ...(to !== undefined && { to }),
          },
        },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    );
  },
);

/** The published pages that hold the words of `q`. The words are never logged (DEP-10). */
export const searchPages = cache(
  async (
    q: string,
    cursor?: string,
    org?: string,
    type?: string,
    category?: string,
    from?: string,
    to?: string,
  ) => {
    const api = await client();
    return outcome(
      api.GET("/public/v1/search", {
        params: {
          query: {
            q,
            limit: PAGE_SIZE,
            ...(cursor !== undefined && { cursor }),
            ...(org !== undefined && { org }),
            ...(type !== undefined && { type }),
            ...(category !== undefined && { category }),
            ...(from !== undefined && { from }),
            ...(to !== undefined && { to }),
          },
        },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    );
  },
);

export const listOrganizations = cache(async (cursor?: string, limit = PAGE_SIZE) => {
  const api = await client();
  return outcome(
    api.GET("/public/v1/organizations", {
      params: { query: { limit, ...(cursor !== undefined && { cursor }) } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
});

export const readOrganization = cache(async (slug: string) => {
  const api = await client();
  return outcome(
    api.GET("/public/v1/organizations/{org_slug}", {
      params: { path: { org_slug: slug } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
});

export const readPublication = cache(async (org: string, slug: string) => {
  const api = await client();
  return outcome(
    api.GET("/public/v1/publications/{org_slug}/{slug}", {
      params: { path: { org_slug: org, slug } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
});

export const listPages = cache(async (org: string, slug: string, order: Order, cursor?: string) => {
  const api = await client();
  return outcome(
    api.GET("/public/v1/publications/{org_slug}/{slug}/pages", {
      params: {
        path: { org_slug: org, slug },
        query: { order, limit: PAGES_SIZE, ...(cursor !== undefined && { cursor }) },
      },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
});

export const readPage = cache(async (org: string, slug: string, number: number) => {
  const api = await client();
  return outcome(
    api.GET("/public/v1/publications/{org_slug}/{slug}/pages/{number}", {
      params: { path: { org_slug: org, slug, number } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
});

/** The positions of the words read in the images and scanned PDFs of a page, to highlight them. The
 * contract does not type them. */
export const readPositions = cache(async (org: string, slug: string, number: number) => {
  const api = await client();
  return outcome(
    api.GET("/public/v1/publications/{org_slug}/{slug}/pages/{number}/positions", {
      params: { path: { org_slug: org, slug, number } },
      signal: AbortSignal.timeout(EXTRA_TIMEOUT_MS),
    }),
  );
});

/** Why a screen cannot be shown. A list has no 404 of its own: that is an outage of the API. */
export function failureOf(...lists: Outcome<unknown>[]): Failure | null {
  for (const list of lists) {
    if (!list.ok) return list.failure === "notFound" ? "unavailable" : list.failure;
  }
  return null;
}
