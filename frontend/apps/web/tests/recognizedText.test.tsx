// E6.5: the recognised text and the derived files of an archived page.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SLICE_SIZE, slicesOf } from "../src/features/documents/textSlices";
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
const archived = {
  ...A,
  state: "archived",
  number: 12,
  can: {},
  blocks: [],
  consents: [],
  seal: {
    sealed_hash: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    sealed_hash_short: "9f86d081",
    archived_at: "2026-12-11T14:18:00Z",
    archived_by: { id: "u1", display_name: "Auteur fictif", orcid: null },
    manifest_version: 1,
  },
  citation: { text: "Mouyondzi, page 12, archivée le 11/12/2026", public_identifier: null },
};
const recognised = (plain_text: string, quality_score: number | null = 0.87) => ({
  engine: "tesseract",
  engine_version: "5.3",
  quality_score,
  plain_text,
  layout_file_id: null,
});
const thumbnail = {
  file_id: "f1",
  kind: "thumbnail",
  media_type: "image/webp",
  size_bytes: 2048,
  engine: "pyvips",
  engine_version: "8.15",
};
const block = (position: number, text: unknown, derivatives: unknown[] = []) => ({
  block_id: `b${position}`,
  position,
  type: "image",
  text,
  derivatives,
});

async function openPage(answer: (request: Request, path: string) => Response | null) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [A], next_cursor: null });
      }
      const custom = answer(request, path);
      if (custom !== null) return custom;
      return path === `/api/v1/pages/${A.id}` ? json(archived, 200, { ETag: '"a2"' }) : null;
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  return fetch;
}
const textOf = (blocks: unknown[]) => (request: Request, path: string) =>
  path === `/api/v1/pages/${A.id}/text` ? json({ page_id: A.id, blocks }) : null;
const calls = (fetch: ReturnType<typeof serve>, suffix: string) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => new URL(r.url).pathname.endsWith(suffix));

describe("recognised text slices", () => {
  it("cuts at a word and loses nothing", () => {
    const text = `${"mot ".repeat(4000)}fin`;
    const slices = slicesOf(text, 100);
    expect(slices.join("")).toBe(text);
    expect(slices[0]?.length).toBeLessThanOrEqual(SLICE_SIZE);
    expect(slices[0]?.endsWith(" ")).toBe(true);
    expect(slicesOf(text, 1)).toHaveLength(1);
  });
  it("cuts a string without any space at the size", () => {
    expect(slicesOf("x".repeat(SLICE_SIZE * 2 + 1), 1)[0]).toHaveLength(SLICE_SIZE);
  });
});

describe("recognised text (E6.5)", () => {
  it("shows the blocks in order, with engine and quality, as a proposal of the machine", async () => {
    await openPage(
      textOf([block(1, recognised("Premier texte")), block(2, recognised("Second texte", null))]),
    );
    expect(await screen.findByText("Premier texte")).toBeTruthy();
    const blocks = screen.getAllByRole("article");
    expect(blocks).toHaveLength(2);
    expect(within(blocks[0] as HTMLElement).getByText(/tesseract 5\.3/)).toBeTruthy();
    expect(within(blocks[0] as HTMLElement).getByText(/Qualité estimée : 87 %/)).toBeTruthy();
    expect(within(blocks[1] as HTMLElement).getByText(/Qualité non évaluée/)).toBeTruthy();
    expect(screen.getByText(/le contenu scellé de cette page reste l'original/)).toBeTruthy();
    await expectAccessible();
  });

  it("says plainly that a block has nothing to read, without an error", async () => {
    await openPage(textOf([block(1, null)]));
    expect(await screen.findByText("Aucun texte reconnu pour ce bloc.")).toBeTruthy();
    expect(screen.queryByText(/Moteur/)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows a huge text a slice at a time", async () => {
    await openPage(textOf([block(1, recognised("a".repeat(500_000)))]));
    expect(
      await screen.findByText(`${SLICE_SIZE} caractères affichés sur 500000`, { exact: false }),
    ).toBeTruthy();
    const length = () => document.querySelector(".recognized-text")?.textContent?.length ?? 0;
    expect(length()).toBe(SLICE_SIZE);
    fireEvent.click(screen.getByRole("button", { name: "Afficher la suite" }));
    await waitFor(() => expect(document.querySelectorAll(".recognized-text")).toHaveLength(2));
  });

  it("explains a draft (409) without offering to try again", async () => {
    await openPage((_, path) =>
      path.endsWith("/text") ? json({ status: 409, code: "PAGE_NOT_ARCHIVED" }, 409) : null,
    );
    expect(await screen.findByText(/lisible qu'une fois la page archivée/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("treats a page that is not readable (404) like any missing page", async () => {
    await openPage((_, path) =>
      path.endsWith("/text") ? json({ status: 404, code: "NOT_FOUND" }, 404) : null,
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toMatch(/retir|restreint/i);
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  /** One light copy; the link is valid until `expires_at`. */
  async function openWithLink(expires_at: string) {
    let issued = 0;
    const fetch = await openPage((_, path) => {
      if (path.endsWith("/text")) {
        return json({
          page_id: A.id,
          blocks: [block(1, recognised("Texte"), [{ ...thumbnail, kind: "light_copy" }])],
        });
      }
      if (!path.endsWith(":download-url")) return null;
      issued += 1;
      return json({ url: `https://files.test/${issued}`, expires_at });
    });
    return { fetch, issued: () => issued };
  }

  it("asks for the link of a file only when it is wanted, for this page only", async () => {
    const { fetch } = await openWithLink(new Date(Date.now() + 60_000).toISOString());
    const open = await screen.findByRole("button", { name: /Ouvrir : Copie légère/ });
    expect(calls(fetch, ":download-url")).toHaveLength(0);
    fireEvent.click(open);
    const link = await screen.findByRole("link", { name: /Copie légère \(bloc 1\)/ });
    expect(link.getAttribute("href")).toBe("https://files.test/1");
    expect(new URL(calls(fetch, ":download-url")[0]?.url ?? "http://x").pathname).toContain(
      `/pages/${A.id}/derived-files/f1`,
    );
  });

  it("does not keep a link past its expiry: the button comes back and asks for a new one", async () => {
    const { issued } = await openWithLink("2020-01-01T00:00:00Z");
    fireEvent.click(await screen.findByRole("button", { name: /Ouvrir : Copie légère/ }));
    await waitFor(() => expect(issued()).toBe(1));
    fireEvent.click(await screen.findByRole("button", { name: /Ouvrir : Copie légère/ }));
    await waitFor(() => expect(issued()).toBe(2));
  });

  it("keeps a failed file apart from the rest of the block", async () => {
    await openPage((_, path) => {
      if (path.endsWith("/text")) {
        return json({
          page_id: A.id,
          blocks: [block(1, recognised("Reste lisible"), [thumbnail])],
        });
      }
      return path.endsWith(":download-url") ? json({ status: 404, code: "NOT_FOUND" }, 404) : null;
    });
    fireEvent.click(await screen.findByRole("button", { name: /Afficher : Miniature/ }));
    expect(await screen.findByRole("button", { name: "Demander un nouveau lien" })).toBeTruthy();
    expect(screen.getByText("Reste lisible")).toBeTruthy();
  });
});
