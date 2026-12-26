// Fictitious answers of the public API, and what the portal asked for.
import { vi } from "vitest";

import type {
  components,
  PageBlock,
  PageSummary,
  PublicationSummary,
  PublicPage,
  SearchHit,
} from "../lib/api";

export const publication = (over: Partial<PublicationSummary> = {}): PublicationSummary => ({
  org: { slug: "lokanda", name: "Communauté des piroguiers de Lokanda" },
  slug: "paroles",
  title: "Paroles de piroguiers",
  description: "Entretiens sur les crues.",
  category: "histoire",
  doc_type: "Entretiens",
  language: "fr",
  date: { start: "1974-01-01", end: "1974-12-31", precision: "year" },
  published_at: "2026-12-11T10:00:00Z",
  public_page_count: 17,
  ...over,
});

export const detail = (
  over: Partial<components["schemas"]["PublicationDetail"]> = {},
): components["schemas"]["PublicationDetail"] => ({
  ...publication(),
  license: "CC-BY-SA-4.0",
  download_terms: "download_allowed",
  download_allowed: true,
  expires_at: "2030-12-31T00:00:00Z",
  ...over,
});

export const pageSummary = (over: Partial<PageSummary> = {}): PageSummary => ({
  number: 12,
  title: "Le jour de la crue",
  date: { start: "1958-01-01", end: "1958-12-31", precision: "year" },
  is_partial: false,
  withdrawn: false,
  thumbnail: "/public/v1/publications/lokanda/paroles/pages/12/files/thumbnail",
  ...over,
});

export const block = (over: Partial<PageBlock> = {}): PageBlock => ({
  position: 1,
  type: "text",
  html: "<p>Ce matin l’eau a pris les étals.</p>",
  media: null,
  caption: null,
  language: "fr",
  trust: {
    status: "documented_fact",
    origin: "human",
    validation_level: "validated",
    validated_by: "Archiviste fictive",
    validated_at: "2026-12-02T09:00:00Z",
  },
  unsourced: false,
  sources: [],
  attribution_labels: [],
  ...over,
});

export const publicPage = (over: Partial<PublicPage> = {}): PublicPage => ({
  publication: { org: publication().org, slug: "paroles", title: "Paroles de piroguiers" },
  number: 12,
  title: "Le jour de la crue",
  date: { start: "1958-01-01", end: "1958-12-31", precision: "year" },
  archived_at: "2026-11-23T10:14:03Z",
  citation: {
    text: "Paroles de piroguiers, page 12, archivée le 23/11/2026",
    public_identifier: "lokanda/paroles/p/12",
  },
  permalink: "https://portail.example/p/lokanda/paroles/12",
  is_partial: false,
  blocks: [block()],
  erratum: null,
  corrects: null,
  withdrawn_notice: null,
  download_allowed: true,
  public_sha256: "9f2c".repeat(16),
  navigation: { previous_number: 11, next_number: 14 },
  ...over,
});

export const hit = (over: Partial<SearchHit> = {}): SearchHit => ({
  publication: publicPage().publication,
  number: 12,
  title: "Le jour de la crue",
  date: { start: "1958-01-01", end: "1958-12-31", precision: "year" },
  snippet: "Au <mark>marché</mark>, les vendeuses",
  citation: publicPage().citation,
  permalink: "https://portail.example/p/lokanda/paroles/12",
  page: "/public/v1/publications/lokanda/paroles/pages/12",
  ...over,
});

export const found = (items: SearchHit[], total: number, next: string | null = null) => ({
  body: { items, next_cursor: next, total_estimate: total },
});

/** `raw` is sent as it is: an answer that is not JSON. */
export type Answer = { status?: number; body?: unknown; raw?: string } | Error;

/** Answers by path; returns the requests made. */
export function stubApi(answers: Record<string, Answer>): Request[] {
  const requests: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: Request) => {
      requests.push(input);
      const answer = answers[new URL(input.url).pathname];
      if (answer === undefined) throw new Error(`unexpected ${input.url}`);
      if (answer instanceof Error) return Promise.reject(answer);
      if (answer.raw !== undefined) return Promise.resolve(new Response(answer.raw));
      return Promise.resolve(Response.json(answer.body ?? {}, { status: answer.status ?? 200 }));
    }),
  );
  return requests;
}

export const list = (items: unknown[], next: string | null = null) => ({
  body: { items, next_cursor: next },
});
