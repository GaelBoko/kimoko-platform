// Fictitious publications and the API of "Sur le portail" (E12.5a), for the screen and its entry.
import type { components } from "@kimoko/api-private";
import { screen, waitFor, within } from "@testing-library/react";
import { expect } from "vitest";

import { DOC } from "../documentsFixtures";
import { fakeClient, json, renderApp, serve, signedIn } from "../support";
import { archivedDocument, P1, publicationApi, REQ, request } from "./fixtures";

export type Publication = components["schemas"]["PublicationOut"];
export const PUB = "0193a000-0000-7000-8000-0000000000f1";
export const SCREEN = `/documents/${DOC}/publication`;
export const URL_PUBLIC = "https://portail.test/p/musee/carnets";
export const REASON = "Vérification demandée par la famille d'un témoin.";
export const NONE = { update: false, withdraw: false, suspend: false, resume: false };

export const page = (number: number, patch: Partial<Publication["pages"][number]> = {}) => ({
  page_id: `${P1.slice(0, -3)}${String(number).padStart(3, "0")}`,
  number,
  is_full_page: true,
  published_at: "2026-12-12T10:00:00Z",
  withdrawn_at: null,
  ...patch,
});

export function publication(patch: Partial<Publication> = {}): Publication {
  const state = patch.state ?? "published";
  return {
    id: PUB,
    request_id: REQ,
    document_id: DOC,
    state,
    public_title: "Carnets du marché",
    public_slug: "carnets",
    published_at: "2026-12-12T10:00:00Z",
    ended_at: null,
    expires_at: "2027-03-31T10:00:00Z",
    public_url: state === "published" ? URL_PUBLIC : null,
    license: "CC-BY-NC-4.0",
    download_terms: "view_only",
    include_future_pages: true,
    pages: [1, 2, 3, 4, 6, 7, 8].map((n) => page(n, { is_full_page: n !== 3 })),
    can: { ...NONE, update: true, withdraw: true },
    ...patch,
  };
}

export const event = (name: string, day: string, details: Record<string, string> = {}) => ({
  id: PUB,
  event: name,
  actor_id: null,
  occurred_at: `2026-12-${day}T10:00:00Z`,
  details,
});

export interface World {
  publications?: Publication[];
  history?: ReturnType<typeof event>[];
  /** Whose document it is: by default the member's own. */
  author?: boolean;
  canUpdate?: boolean;
  request?: Partial<ReturnType<typeof request>> | null;
  answer?: (path: string, url: URL) => Response | null;
}

export function open(path: string, world: World = {}) {
  const { publications = [publication()], history = [], author = true } = world;
  const api = publicationApi((req, at) => {
    const custom = world.answer?.(at, new URL(req.url)) ?? null;
    if (custom !== null) return custom;
    if (at === "/api/v1/publications") return json({ items: publications, next_cursor: null });
    if (at.endsWith("/history")) return json({ items: history, next_cursor: null });
    const one = publications.find((p) => at === `/api/v1/publications/${p.id}`);
    if (one !== undefined) return json(one, 200, { ETag: '"p1"' });
    const state = publications[0]?.state ?? "draft";
    if (at === `/api/v1/publication-requests/${REQ}` && world.request !== null) {
      const can = { update: false, submit: false, cancel: false, authorize: false, recheck: false };
      return json(request({ state, can, ...world.request }), 200, { ETag: '"r1"' });
    }
    if (at === "/api/v1/publication-requests") {
      const items = author && publications.length > 0 ? [request({ state })] : [];
      return json({ items, next_cursor: null });
    }
    return null;
  });
  const fetch = serve((req) =>
    new URL(req.url).pathname === `/api/v1/documents/${DOC}` && !author
      ? json({ ...archivedDocument, author_id: PUB, can: { update: world.canUpdate ?? false } })
      : api(req),
  );
  window.history.replaceState(null, "", path);
  renderApp(fakeClient(signedIn()), path);
  return fetch;
}

export const reads = (fetch: ReturnType<typeof serve>, end: string) =>
  fetch.mock.calls.filter(([r]) => new URL(r.url).pathname.endsWith(end)).length;

export const portal = async () =>
  within(await screen.findByRole("region", { name: "Sur le portail" }));

/** The definition list of the section, as read: label → value. */
export async function facts() {
  await waitFor(async () => expect((await portal()).queryAllByRole("term")).not.toHaveLength(0));
  const section = await portal();
  const values = section.getAllByRole("definition").map((dd) => dd.textContent);
  return Object.fromEntries(
    section.getAllByRole("term").map((dt, i) => [dt.textContent, values[i]]),
  );
}

export const withdrawn = (patch: Partial<Publication> = {}) =>
  publication({ state: "withdrawn", ended_at: "2026-12-28T10:00:00Z", can: NONE, ...patch });
