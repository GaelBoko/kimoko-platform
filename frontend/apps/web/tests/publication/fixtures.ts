// Fictitious publication requests and the API of the publication screen (E10.5a).
import type { components } from "@kimoko/api-private";

import { DOC, document, documentsApi } from "../documentsFixtures";
import { type Api, json } from "../support";

type RequestOut = components["schemas"]["PublicationRequestOut"];

export const REQ = "0193a000-0000-7000-8000-0000000000e1";
export const P1 = "0193a000-0000-7000-8000-0000000000a1";
export const P2 = "0193a000-0000-7000-8000-0000000000a2";

export const archivedDocument = {
  ...document,
  state: "archived",
  pages: { archived: 2, drafts: 0 },
  can: { update: true, archive_pages: true },
};

const archivedPage = (id: string, number: number, title: string) => ({
  id,
  document_id: DOC,
  state: "archived",
  number,
  draft_position: null,
  title,
  section_label: null,
  date: { start: null, end: null, precision: "undated" },
  author_label: null,
  unsourced_accepted: false,
  corrects_page_id: null,
  created_at: "2026-12-01T08:00:00Z",
  updated_at: "2026-12-01T08:00:00Z",
});

export const pages = [archivedPage(P1, 1, "Arrivée au village"), archivedPage(P2, 2, "Le marché")];

export function request(patch: Partial<RequestOut> = {}): RequestOut {
  return {
    id: REQ,
    document_id: DOC,
    state: "draft",
    requested_at: "2026-12-20T08:00:00Z",
    updated_at: "2026-12-20T08:00:00Z",
    public_title: "Carnets",
    public_description: null,
    license: null,
    download_terms: "view_only",
    expires_at: null,
    include_future_pages: true,
    scope: [{ type: "document", excluded: false }],
    resolved_scope: {
      pages: [
        { page_id: P1, number: 1, blocks: "all" },
        { page_id: P2, number: 2, blocks: "all" },
      ],
      excluded_pages: [],
      future_pages_included: true,
    },
    scope_error: null,
    warnings: [],
    last_check_run: null,
    can: { update: true, submit: true, cancel: true, authorize: false, recheck: false },
    ...patch,
  };
}

/** The document, its archived pages; `answer` takes the publication requests (null: 404). */
export function publicationApi(
  answer: (request: Request, path: string) => Response | null = () => null,
): Api {
  return documentsApi((req) => {
    const path = new URL(req.url).pathname;
    if (path === `/api/v1/documents/${DOC}`) return json(archivedDocument, 200, { ETag: '"d1"' });
    if (path === `/api/v1/documents/${DOC}/pages`) {
      return json({ items: pages, next_cursor: null });
    }
    return answer(req, path);
  });
}
