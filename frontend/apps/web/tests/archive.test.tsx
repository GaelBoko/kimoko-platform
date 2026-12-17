// E5.9: archiving a page from its editor.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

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
const detail = { ...A, can: { edit: true, archive: true }, blocks: [], consents: [] };
const HASH = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08";

const passed = { code: "title_present", outcome: "passed", message: null, block_ids: null };
const ready = {
  page_id: A.id,
  next_number: 12,
  checks: [passed],
  can_archive: true,
  preview: {
    pdf_url: "/api/v1/files/content/jeton",
    expires_at: "2026-12-11T14:30:00Z",
    sha256: HASH,
    page_count: 1,
  },
  archive_token: "token-1",
  token_expires_at: "2026-12-11T14:35:00Z",
  warning_text: "Cette page deviendra définitive.",
};
const unsourced = {
  ...ready,
  can_archive: false,
  preview: null,
  archive_token: null,
  token_expires_at: null,
  checks: [
    passed,
    {
      code: "source_or_unsourced_accepted",
      outcome: "failed",
      message: "1 bloc n'a pas de source.",
      block_ids: null,
    },
  ],
};
const sealed = {
  page_id: A.id,
  state: "archived",
  number: 12,
  seal: {
    sealed_hash: HASH,
    sealed_hash_short: "9f86d081",
    archived_at: "2026-12-11T14:18:00Z",
    archived_by: { id: "u1", display_name: "Auteur fictif", orcid: null },
    manifest_version: 1,
  },
  citation: { text: "Mouyondzi, page 12, archivée le 11/12/2026", public_identifier: null },
  document_state: "archived",
};

async function openEditor(answer: (request: Request, path: string) => Response | null) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [A], next_cursor: null });
      }
      const custom = answer(request, path);
      if (custom !== null) return custom;
      return path === `/api/v1/pages/${A.id}` ? json(detail, 200, { ETag: '"a1"' }) : null;
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  return fetch;
}
async function openDialog(answer: (request: Request, path: string) => Response | null) {
  const fetch = await openEditor(answer);
  fireEvent.click(await screen.findByRole("button", { name: "Archiver…" }));
  const dialog = within(await screen.findByRole("alertdialog"));
  return { fetch, dialog };
}
const sent = (fetch: ReturnType<typeof serve>, suffix: string) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => new URL(r.url).pathname.endsWith(suffix));

describe("archive a page (E5.9)", () => {
  it("archives only after the preview is confirmed, then shows the seal and the citation", async () => {
    const { fetch, dialog } = await openDialog((_, path) =>
      path.endsWith("archive:preview")
        ? json(ready)
        : path.endsWith("/archive")
          ? json(sealed)
          : null,
    );
    const link = await dialog.findByRole("link", { name: /Ouvrir l’aperçu \(1 page/ });
    expect(link.getAttribute("href")).toBe("/api/v1/files/content/jeton");
    await expectAccessible();
    const confirm = dialog.getByRole("button", { name: "Archiver définitivement" });
    fireEvent.click(confirm);
    expect(dialog.getByText(/cochez la case/)).toBeTruthy();
    expect(sent(fetch, "/archive")).toHaveLength(0);

    fireEvent.click(dialog.getByRole("checkbox", { name: "J’ai relu l’aperçu." }));
    fireEvent.click(confirm);
    expect(await dialog.findByRole("heading", { name: "Page 12 archivée" })).toBeTruthy();
    const post = sent(fetch, "/archive")[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toEqual({ archive_token: "token-1", confirm: true });
    expect(dialog.getByText(sealed.citation.text)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Afficher en entier" }));
    expect(dialog.getByText(HASH)).toBeTruthy();
    const exit = dialog.getByRole("button", { name: "Retour à l’atelier" });
    expect(document.activeElement).toBe(exit);
    await expectAccessible();
    fireEvent.click(exit);
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("offers to accept « Non sourcé », with If-Match, then checks again", async () => {
    let accepted = false;
    const { fetch, dialog } = await openDialog((request, path) => {
      if (path.endsWith("archive:preview")) return json(accepted ? ready : unsourced);
      if (request.method !== "PATCH") return null;
      accepted = true;
      return json({ ...detail, unsourced_accepted: true }, 200, { ETag: '"a2"' });
    });
    expect(await dialog.findByText("1 bloc n'a pas de source.")).toBeTruthy();
    expect(dialog.queryByRole("button", { name: "Archiver définitivement" })).toBeNull();
    await expectAccessible();
    fireEvent.click(dialog.getByRole("checkbox", { name: /Archiver quand même/ }));
    expect(await dialog.findByRole("button", { name: "Archiver définitivement" })).toBeTruthy();
    expect(document.activeElement).toBe(dialog.getByRole("button", { name: "Annuler" }));
    const patch = fetch.mock.calls.map(([r]) => r).find((r) => r.method === "PATCH");
    expect(patch?.headers.get("If-Match")).toBe('"a1"');
    expect(await patch?.json()).toEqual({ unsourced_accepted: true });
  });

  it("archives nothing when the page changed, and asks for a new preview", async () => {
    const { fetch, dialog } = await openDialog((_, path) =>
      path.endsWith("archive:preview")
        ? json(ready)
        : path.endsWith("/archive")
          ? json({ status: 409, code: "ARCHIVE_TOKEN_STALE" }, 409)
          : null,
    );
    fireEvent.click(await dialog.findByRole("checkbox", { name: "J’ai relu l’aperçu." }));
    fireEvent.click(dialog.getByRole("button", { name: "Archiver définitivement" }));
    expect(await dialog.findByText(/Rien n’a été archivé/)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Refaire l’aperçu" }));
    const box = await dialog.findByRole<HTMLInputElement>("checkbox", {
      name: "J’ai relu l’aperçu.",
    });
    // The new preview has to be read again.
    expect(box.checked).toBe(false);
    expect(sent(fetch, "archive:preview")).toHaveLength(2);
  });

  it("sends the same key again after a lost answer", async () => {
    let attempts = 0;
    const { fetch, dialog } = await openDialog((_, path) => {
      if (path.endsWith("archive:preview")) return json(ready);
      if (!path.endsWith("/archive")) return null;
      attempts += 1;
      return attempts === 1 ? json({ status: 502 }, 502) : json(sealed);
    });
    fireEvent.click(await dialog.findByRole("checkbox", { name: "J’ai relu l’aperçu." }));
    const confirm = dialog.getByRole("button", { name: "Archiver définitivement" });
    fireEvent.click(confirm);
    expect(await dialog.findByRole("alert")).toBeTruthy();
    fireEvent.click(confirm);
    await dialog.findByRole("heading", { name: "Page 12 archivée" });
    const keys = sent(fetch, "/archive").map((r) => r.headers.get("Idempotency-Key"));
    expect(keys[0]).toBe(keys[1]);
  });

  it("shows the seal and the citation of a page already archived", async () => {
    const { seal, citation } = sealed;
    const archived = { ...detail, state: "archived", number: 12, seal, citation, can: {} };
    await openEditor((_, path) =>
      path === `/api/v1/pages/${A.id}` ? json(archived, 200, { ETag: '"a2"' }) : null,
    );
    expect(await screen.findByText(citation.text)).toBeTruthy();
    expect(screen.getByText("Auteur fictif")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Archiver…" })).toBeNull();
    await expectAccessible();
  });

  it("does not offer archiving to who may only edit (H-08)", async () => {
    await openEditor((_, path) =>
      path === `/api/v1/pages/${A.id}`
        ? json({ ...detail, can: { edit: true, archive: false } }, 200, { ETag: '"a1"' })
        : null,
    );
    expect(await screen.findByRole("heading", { name: "Page A" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Archiver…" })).toBeNull();
  });

  it("explains a page that is too large", async () => {
    const { dialog } = await openDialog((_, path) =>
      path.endsWith("archive:preview") ? json({ status: 413, code: "PAGE_TOO_LARGE" }, 413) : null,
    );
    expect((await dialog.findByRole("alert")).textContent).toContain("trop volumineux");
  });
});
