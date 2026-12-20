// Fictitious profile, document and API of the document screens.
import { fireEvent, screen } from "@testing-library/react";

import { type Api, json } from "./support";

export const ORG = "0193a000-0000-7000-8000-00000000000b";
export const ME = "0193a000-0000-7000-8000-0000000000ff";
export const DOC = "0193a000-0000-7000-8000-0000000000d1";
export const ETAG = '"v1"';

const organization = { id: ORG, slug: "musee", name: "Musée du fleuve", is_main: false };

const me = {
  id: ME,
  display_name: "Auteur Dev",
  email: "author@dev.local",
  orcid: null,
  locale: "fr",
  platform_roles: [],
  pending_invitations: [],
  default_organization_id: ORG,
  memberships: [{ organization, roles: ["author"] }],
};

interface Ref {
  id: string;
  slug: string;
  title: string;
  state: string;
}

export const document = {
  id: DOC,
  slug: "mouyondzi",
  title: "Mouyondzi",
  description: null,
  author_id: ME,
  is_institutional: false,
  state: "in_construction",
  internal_visibility: "org",
  language: "fr",
  category: null,
  doc_type: null,
  continues_document_id: null,
  continues: null as Ref | null,
  followed_by: [] as Ref[],
  created_at: "2026-12-01T08:00:00Z",
  updated_at: "2026-12-01T08:00:00Z",
  pages: { archived: 0, drafts: 0 },
  can: { update: true, archive_pages: true },
};

export function page(suffix: string, title: string) {
  return {
    id: `0193a000-0000-7000-8000-0000000000${suffix}`,
    document_id: DOC,
    state: "draft",
    number: null,
    draft_position: 1,
    title,
    section_label: null,
    date: { start: null, end: null, precision: "undated" },
    author_label: null,
    unsourced_accepted: false,
    corrects_page_id: null as string | null,
    corrects_page: null as { id: string; number: number } | null,
    errata: [] as { page_id: string; number: number }[],
    seal: null,
    citation: null,
    created_at: "2026-12-01T08:00:00Z",
    updated_at: "2026-12-01T08:00:00Z",
  };
}

/** One document of mine; `answer` takes over the document and page routes. */
export function documentsApi(answer: (request: Request) => Response | null = () => null): Api {
  return (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/me") return json(me);
    if (path === `/api/v1/organizations/${ORG}`) {
      return json({ ...organization, hosting_country: "CG", public_profile: {}, can: {} });
    }
    const custom = answer(request);
    if (custom !== null) return custom;
    if (path === "/api/v1/documents") return json({ items: [document], next_cursor: null });
    if (path === `/api/v1/documents/${DOC}`) return json(document, 200, { ETag: ETAG });
    if (path === `/api/v1/documents/${DOC}/pages`) return json({ items: [], next_cursor: null });
    return json({ status: 404, code: "NOT_FOUND" }, 404);
  };
}

export async function openDocuments() {
  fireEvent.click(await screen.findByRole("link", { name: "Mes documents" }));
}
