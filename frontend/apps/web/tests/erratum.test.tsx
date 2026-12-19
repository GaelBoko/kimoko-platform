// E8.2 (front): preparing an erratum from an archived page, and the links between the two.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DOC, documentsApi, openDocuments, page } from "./documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "./support";

resetBetweenTests();

const A = page("a1", "Page A");
const E = page("e1", "Erratum — page 12");
const seal = {
  sealed_hash: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
  sealed_hash_short: "9f86d081",
  archived_at: "2026-12-11T14:18:00Z",
  archived_by: { id: "u1", display_name: "Auteur fictif", orcid: null },
  manifest_version: 1,
};
const archived = {
  ...A,
  state: "archived",
  number: 12,
  can: { create_erratum: true },
  blocks: [],
  consents: [],
  seal,
  citation: { text: "Mouyondzi, page 12, archivée le 11/12/2026", public_identifier: null },
};
const draftErratum = {
  ...E,
  draft_position: 2,
  corrects_page_id: A.id,
  corrects_page: { id: A.id, number: 12 },
  can: { edit: true, archive: true },
  blocks: [],
  consents: [],
};

/** Opens page A from the workshop; `answer` takes over any other route. */
async function openPage(
  detail: object,
  answer: (request: Request, path: string) => Response | null = () => null,
) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [A], next_cursor: null });
      }
      if (path.endsWith("/text")) return json({ page_id: A.id, blocks: [] });
      const custom = answer(request, path);
      if (custom !== null) return custom;
      return path === `/api/v1/pages/${A.id}` ? json(detail, 200, { ETag: '"a2"' }) : null;
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  await screen.findByRole("heading", { name: "Page A" });
  return fetch;
}
const posts = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === "POST" && new URL(r.url).pathname.endsWith("/errata"));
const createButton = () => screen.getByRole("button", { name: "Préparer un erratum" });

describe("erratum (E8.2 front)", () => {
  it("prepares an erratum with an Idempotency-Key and opens its editor", async () => {
    const fetch = await openPage(archived, (request, path) => {
      if (path === `/api/v1/pages/${A.id}/errata`) return json(draftErratum, 201, { ETag: '"e1"' });
      if (path === `/api/v1/pages/${E.id}`) return json(draftErratum, 200, { ETag: '"e1"' });
      return null;
    });
    await expectAccessible();
    fireEvent.click(createButton());
    await screen.findByRole("heading", { name: "Erratum — page 12" });
    expect(posts(fetch)).toHaveLength(1);
    const request = posts(fetch)[0];
    expect(request?.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(await request?.json()).toEqual({});
    // The erratum in construction says what it corrects, with a link to it.
    expect(screen.getByText("Corrige la", { exact: false })).toBeTruthy();
    expect(screen.getByRole("link", { name: "page 12" }).getAttribute("href")).toBe(
      `/pages/${A.id}`,
    );
    await expectAccessible();
  });

  it.each([
    [422, "ERRATUM_TARGET_INVALID", "Seule une page archivée peut être corrigée par un erratum."],
    [
      409,
      "DOCUMENT_SEALED",
      "Le document est scellé : plus aucune page ne peut y être ajoutée, pas même un erratum.",
    ],
    [500, "INTERNAL_ERROR", "L’erratum n’a pas pu être préparé. Réessayez dans un instant."],
  ])("explains a %i %s refusal without showing the server's text", async (status, code, text) => {
    const fetch = await openPage(archived, (request, path) =>
      path.endsWith("/errata") ? json({ status, code, detail: "texte brut" }, status) : null,
    );
    fireEvent.click(createButton());
    expect((await screen.findByRole("alert")).textContent).toBe(text);
    expect(screen.queryByText("texte brut")).toBeNull();
    // The server answered: a new click is a new intent, with a new key.
    fireEvent.click(createButton());
    await waitFor(() => expect(posts(fetch)).toHaveLength(2));
    expect(posts(fetch)[1]?.headers.get("Idempotency-Key")).not.toBe(
      posts(fetch)[0]?.headers.get("Idempotency-Key"),
    );
  });

  it("is not offered without can.create_erratum", async () => {
    await openPage({ ...archived, can: {} });
    expect(screen.queryByRole("button", { name: "Préparer un erratum" })).toBeNull();
  });

  it("lets a guest prepare an erratum without archiving it", async () => {
    const guestDraft = { ...draftErratum, can: { edit: true } };
    await openPage(archived, (request, path) => {
      if (path.endsWith("/errata")) return json(guestDraft, 201, { ETag: '"e1"' });
      if (path === `/api/v1/pages/${E.id}`) return json(guestDraft, 200, { ETag: '"e1"' });
      return null;
    });
    fireEvent.click(createButton());
    await screen.findByRole("heading", { name: "Erratum — page 12" });
    expect(screen.getByRole("button", { name: /^Fiche de la page/ })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Archiver la page" })).toBeNull();
  });

  it("is not sent offline", async () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const fetch = await openPage(archived);
    expect(createButton().getAttribute("aria-disabled")).toBe("true");
    expect(
      screen.getByText("Vous êtes hors connexion : reconnectez-vous pour préparer un erratum."),
    ).toBeTruthy();
    fireEvent.click(createButton());
    expect(posts(fetch)).toHaveLength(0);
  });

  it("points a corrected page to its archived errata, by number", async () => {
    const errata = [
      { page_id: "0193a000-0000-7000-8000-000000000060", number: 60 },
      { page_id: "0193a000-0000-7000-8000-000000000057", number: 57 },
    ];
    await openPage({ ...archived, errata: [errata[0]] });
    expect(screen.getByText("Un erratum existe : voir", { exact: false })).toBeTruthy();
    expect(screen.getByRole("link", { name: "page 60" }).getAttribute("href")).toBe(
      `/pages/${errata[0]?.page_id}`,
    );
  });

  it("lists several errata in the order of their numbers", async () => {
    const errata = [
      { page_id: "0193a000-0000-7000-8000-000000000060", number: 60 },
      { page_id: "0193a000-0000-7000-8000-000000000057", number: 57 },
    ];
    await openPage({ ...archived, errata });
    const note = screen.getByText("2 errata existent : voir", { exact: false });
    const links = Array.from(note.querySelectorAll("a"), (a) => a.textContent);
    expect(links).toEqual(["page 57", "page 60"]);
    await expectAccessible();
  });

  it("shows no erratum link when the server sends none", async () => {
    await openPage(archived);
    expect(screen.queryByText(/erratum existe|errata existent|Corrige la/)).toBeNull();
  });

  it("marks an erratum in the list of pages in construction", async () => {
    serve(
      documentsApi((request) => {
        const path = new URL(request.url).pathname;
        if (path === `/api/v1/documents/${DOC}/pages`) {
          return json({ items: [A, { ...E, corrects_page_id: A.id }], next_cursor: null });
        }
        return null;
      }),
    );
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    await screen.findByRole("link", { name: "Modifier « Erratum — page 12 »" });
    expect(screen.getAllByText("Erratum")).toHaveLength(1);
  });
});
