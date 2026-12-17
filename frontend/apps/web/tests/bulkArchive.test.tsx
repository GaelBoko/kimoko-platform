// E5.9: archiving several pages from the workshop (H-07, ADR 0036).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC, document as DOCUMENT, documentsApi, openDocuments, page } from "./documentsFixtures";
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
const B = page("b2", "Page B");
const BULK = `/api/v1/documents/${DOC}/pages:archive`;

const preview = (id: string, ok = true) => ({
  page_id: id,
  next_number: 12,
  checks: ok
    ? []
    : [{ code: "title_present", outcome: "failed", message: "Titre manquant.", block_ids: null }],
  can_archive: ok,
  preview: ok
    ? { pdf_url: `/pdf/${id}`, expires_at: "2026-12-11T14:30:00Z", sha256: "x", page_count: 1 }
    : null,
  archive_token: ok ? `token-${id}` : null,
  token_expires_at: ok ? "2026-12-11T14:35:00Z" : null,
  warning_text: "Définitif.",
});
const archived = (id: string, number: number) => ({
  page_id: id,
  outcome: "archived",
  number,
  sealed_hash: "9f86d081884c7d65",
});

async function openSelection(
  answer: (request: Request, path: string) => Response | null,
  pages = [A, B],
) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: pages, next_cursor: null });
      }
      return answer(request, path);
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Archiver plusieurs pages…" }));
  return fetch;
}
const previews =
  (refused: string[] = []) =>
  (_: Request, path: string) => {
    const id = /pages\/([^/]+)\/archive:preview$/.exec(path)?.[1];
    return id === undefined ? null : json(preview(id, !refused.includes(id)));
  };
const choose = (name: RegExp) => fireEvent.click(screen.getByRole("checkbox", { name }));
const sent = (fetch: ReturnType<typeof serve>, path: string) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => new URL(r.url).pathname === path);
async function verify(count: string) {
  fireEvent.click(screen.getByRole("button", { name: count }));
  return within(await screen.findByRole("alertdialog"));
}

describe("archive several pages (E5.9)", () => {
  it("sends the pages in screen order, once the previews are confirmed", async () => {
    const fetch = await openSelection((request, path) =>
      path === BULK
        ? json({ results: [archived(A.id, 12), archived(B.id, 13)] })
        : previews()(request, path),
    );
    await expectAccessible();
    // Chosen backwards: the order of the screen wins.
    choose(/Page B/);
    choose(/Page A/);
    const dialog = await verify("Vérifier les 2 pages");
    expect(await dialog.findByText("Elles recevront les numéros 12 à 13")).toBeTruthy();
    // The focus enters the dialog (it stayed on the opener in a real browser).
    expect(screen.getByRole("alertdialog").contains(document.activeElement)).toBe(true);
    await expectAccessible();
    const confirm = dialog.getByRole("button", { name: "Archiver définitivement 2 pages" });
    fireEvent.click(confirm);
    expect(sent(fetch, BULK)).toHaveLength(0);
    fireEvent.click(dialog.getByRole("checkbox", { name: "J’ai relu les 2 aperçus." }));
    fireEvent.click(confirm);
    expect(await dialog.findByRole("heading", { name: "2 pages archivées" })).toBeTruthy();
    const post = sent(fetch, BULK)[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toEqual({
      items: [
        { page_id: A.id, archive_token: `token-${A.id}` },
        { page_id: B.id, archive_token: `token-${B.id}` },
      ],
      confirm: true,
    });
    await expectAccessible();
    fireEvent.click(dialog.getByRole("button", { name: "Retour à l’atelier" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.queryByRole("button", { name: "Quitter la sélection" })).toBeNull();
  });

  it("gives the focus back when the dialog closes", async () => {
    await openSelection(previews());
    choose(/Page A/);
    const check = screen.getByRole("button", { name: "Vérifier la page" });
    const dialog = await verify("Vérifier la page");
    await dialog.findByRole("button", { name: "Archiver définitivement la page" });
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(check));
  });

  it("archives nothing while a page is not ready; it can be removed", async () => {
    await openSelection(previews([B.id]));
    choose(/Page A/);
    choose(/Page B/);
    const dialog = await verify("Vérifier les 2 pages");
    expect(await dialog.findByText("Titre manquant.")).toBeTruthy();
    expect(dialog.queryByRole("button", { name: /Archiver définitivement/ })).toBeNull();
    await expectAccessible();
    fireEvent.click(dialog.getByRole("button", { name: "Retirer du lot : Page B" }));
    expect(
      await dialog.findByRole("button", { name: "Archiver définitivement la page" }),
    ).toBeTruthy();
  });

  it("says where it stopped, and resumes with the pages left", async () => {
    const fetch = await openSelection((request, path) =>
      path === BULK
        ? json({
            results: [
              archived(A.id, 12),
              { page_id: B.id, outcome: "failed", error: { code: "ARCHIVE_TOKEN_STALE" } },
            ],
          })
        : previews()(request, path),
    );
    choose(/Page A/);
    choose(/Page B/);
    const dialog = await verify("Vérifier les 2 pages");
    fireEvent.click(await dialog.findByRole("checkbox", { name: "J’ai relu les 2 aperçus." }));
    fireEvent.click(dialog.getByRole("button", { name: "Archiver définitivement 2 pages" }));
    expect(await dialog.findByRole("heading", { name: "1 page archivée sur 2" })).toBeTruthy();
    expect(dialog.getByText(/Modifiée depuis son aperçu/)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Reprendre avec la page restante" }));
    const box = await dialog.findByRole<HTMLInputElement>("checkbox", {
      name: "J’ai relu l’aperçu.",
    });
    expect(box.checked).toBe(false);
    expect(sent(fetch, `/api/v1/pages/${B.id}/archive:preview`)).toHaveLength(2);
    expect(sent(fetch, `/api/v1/pages/${A.id}/archive:preview`)).toHaveLength(1);
  });

  it("sends the same key again after a lost answer", async () => {
    let attempts = 0;
    const fetch = await openSelection((request, path) => {
      if (path !== BULK) return previews()(request, path);
      attempts += 1;
      return attempts === 1 ? json({ status: 502 }, 502) : json({ results: [archived(A.id, 12)] });
    });
    choose(/Page A/);
    const dialog = await verify("Vérifier la page");
    fireEvent.click(await dialog.findByRole("checkbox", { name: "J’ai relu l’aperçu." }));
    const confirm = dialog.getByRole("button", { name: "Archiver définitivement la page" });
    fireEvent.click(confirm);
    expect(await dialog.findByRole("alert")).toBeTruthy();
    fireEvent.click(confirm);
    await dialog.findByRole("heading", { name: "1 page archivée" });
    const keys = sent(fetch, BULK).map((r) => r.headers.get("Idempotency-Key"));
    expect(keys[0]).toBe(keys[1]);
  });

  it("is not offered without the right on the document", async () => {
    serve(
      documentsApi((request) => {
        const path = new URL(request.url).pathname;
        if (path === `/api/v1/documents/${DOC}`) {
          return json({ ...DOCUMENT, can: { update: true, archive_pages: false } });
        }
        return path === `/api/v1/documents/${DOC}/pages`
          ? json({ items: [A, B], next_cursor: null })
          : null;
      }),
    );
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    expect(await screen.findByText("Page B")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Archiver plusieurs pages…" })).toBeNull();
  });

  it("takes twenty pages at most", async () => {
    const many = Array.from({ length: 21 }, (_, i) => page(`${i + 10}`, `Page ${i + 10}`));
    await openSelection(() => null, many);
    const boxes = screen.getAllByRole<HTMLInputElement>("checkbox");
    boxes.slice(0, 20).forEach((box) => fireEvent.click(box));
    expect(boxes[20]?.disabled).toBe(true);
    expect(screen.getByText("20 pages choisies (20 au plus)")).toBeTruthy();
  });
});
