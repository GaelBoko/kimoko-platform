// Fictitious answers of the public API, and what the portal asked for.
import { vi } from "vitest";

import type { PublicationSummary } from "../lib/api";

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

export type Answer = { status?: number; body?: unknown } | Error;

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
      return Promise.resolve(Response.json(answer.body ?? {}, { status: answer.status ?? 200 }));
    }),
  );
  return requests;
}

export const list = (items: unknown[], next: string | null = null) => ({
  body: { items, next_cursor: next },
});
