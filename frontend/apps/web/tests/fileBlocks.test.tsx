import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { blockTypeOf, mediaTypeOf } from "../src/features/documents/upload";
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
const SHA = "ab".repeat(32);

const IMAGE = {
  id: "0193a000-0000-7000-8000-0000000000f1",
  position: 1,
  type: "image",
  text_content: null,
  text_plain: null,
  file: { id: "file-1", media_type: "image/png", size_bytes: 2_500_000, sha256: SHA },
  caption: "Le débarcadère",
  language: "fr",
  trust: {
    status: "documented_fact",
    origin: "human",
    validation_level: "proposed",
    validated_by: null,
    validated_at: null,
  },
  sensitivity: "none",
  sacred_archive_requested: false,
  unsourced: true,
  sources: [],
  consents: [],
};

interface Server {
  scan?: string;
  blocks?: unknown[];
  can?: { edit: boolean };
  attach?: () => Response;
  announce?: () => Response | null;
}

async function openEditor({
  scan = "clean",
  blocks = [],
  can = { edit: true },
  attach = () => json(IMAGE, 201, { ETag: '"v2"' }),
  announce = () => null,
}: Server = {}) {
  const api = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [A], next_cursor: null });
      }
      if (path === "/api/v1/uploads") {
        const answer = announce();
        if (answer !== null) return answer;
        return json(
          {
            upload_id: "upload-1",
            part_size: 5_242_880,
            parts: [{ part_number: 1, url: "https://files.test/part-1" }],
            expires_at: "2026-12-07T12:00:00Z",
            upload_expires_at: "2026-12-08T12:00:00Z",
          },
          201,
        );
      }
      if (path.startsWith("/api/v1/uploads/")) {
        return json({
          upload_id: "upload-1",
          scan_state: path.endsWith("complete") ? "pending" : scan,
          file_id: scan === "clean" ? "file-1" : null,
          media_type: "image/png",
        });
      }
      if (path.endsWith(":download-url")) {
        return json({ url: "/api/v1/files/content/jeton", expires_at: "2026-12-07T12:00:00Z" });
      }
      if (path === `/api/v1/pages/${A.id}/blocks`) return attach();
      if (request.method === "PATCH") {
        return json({ ...IMAGE, caption: "Nouvelle légende" }, 200, { ETag: '"v2"' });
      }
      if (path !== `/api/v1/pages/${A.id}`) return null;
      return json({ ...A, can, blocks }, 200, { ETag: '"v1"' });
    }),
  );
  // The storage is called with a plain URL, the API with a `Request`.
  const stored: string[] = [];
  const fetch = (input: Request | string) => {
    if (typeof input !== "string") return api(input);
    stored.push(input);
    return Promise.resolve(new Response(null));
  };
  globalThis.fetch = fetch as typeof globalThis.fetch;

  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  await screen.findByRole("heading", { name: "Blocs de la page" });
  return { api, stored };
}

function send(name = "debarcadere.png") {
  const file = new File(["contenu fictif"], name, { type: "image/png" });
  fireEvent.change(screen.getByLabelText("Fichier"), { target: { files: [file] } });
  fireEvent.change(screen.getByLabelText("Légende (facultative)"), {
    target: { value: "Le débarcadère" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ajouter à la page" }));
}

const requests = (api: Awaited<ReturnType<typeof openEditor>>["api"], suffix: string) =>
  api.mock.calls.map(([r]) => r).filter((r) => new URL(r.url).pathname.endsWith(suffix));

describe("file blocks of a page (E4.7e)", () => {
  it("uploads a file, then adds the block with its caption and the ETag of the page", async () => {
    const { api, stored } = await openEditor();
    await expectAccessible();

    send();

    await screen.findByRole("heading", { name: "Bloc 1 · Image" });
    expect(stored).toEqual(["https://files.test/part-1"]);
    const announced = await requests(api, "/api/v1/uploads")[0]?.clone().json();
    expect(announced).toMatchObject({ media_type: "image/png", purpose: "block_file" });
    expect(announced.sha256).toMatch(/^[0-9a-f]{64}$/);
    const [added] = requests(api, "/blocks");
    expect(added?.headers.get("If-Match")).toBe('"v1"');
    expect(await added?.clone().json()).toMatchObject({
      type: "image",
      file_id: "file-1",
      caption: "Le débarcadère",
    });
    // The form is ready for the next file.
    expect(
      screen.getByRole("button", { name: "Ajouter à la page" }).getAttribute("aria-disabled"),
    ).toBe("true");
  });

  it("says why a file is refused and adds nothing", async () => {
    const { api } = await openEditor({ scan: "rejected_type" });

    send();

    expect((await screen.findByRole("alert")).textContent).toContain("type autorisé");
    expect(requests(api, "/blocks")).toEqual([]);
    await expectAccessible();
    fireEvent.click(screen.getByRole("button", { name: "Choisir un autre fichier" }));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no resume for a file refused at the announce", async () => {
    await openEditor({ announce: () => json({ code: "FILE_TOO_LARGE" }, 422) });

    send();

    expect((await screen.findByRole("alert")).textContent).toContain("trop volumineux");
    expect(screen.queryByRole("button", { name: "Reprendre l'envoi" })).toBeNull();
    expect(screen.getByRole("button", { name: "Choisir un autre fichier" })).toBeTruthy();
  });

  it("keeps the verified file when the page refuses the block", async () => {
    let refusals = 1;
    const { api, stored } = await openEditor({
      attach: () =>
        refusals-- > 0 ? json({ code: "FILE_NOT_CLEAN" }, 409) : json(IMAGE, 201, { ETag: '"v2"' }),
    });

    send();
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Ajouter à la page" }));

    await screen.findByRole("heading", { name: "Bloc 1 · Image" });
    expect(stored).toHaveLength(1);
    const keys = requests(api, "/blocks").map((r) => r.headers.get("Idempotency-Key"));
    expect(new Set(keys).size).toBe(1);
  });

  it("asks for a short link only on demand", async () => {
    const { api } = await openEditor({ blocks: [IMAGE] });
    expect(requests(api, ":download-url")).toEqual([]);
    expect(screen.getByText(/Empreinte abababababababab/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Préparer l'ouverture du fichier 1" }));

    const link = await screen.findByRole("link", { name: /Ouvrir le fichier 1/ });
    expect(link.getAttribute("href")).toBe("/api/v1/files/content/jeton");
    await expectAccessible();
  });

  it("keeps the focus on the file and caption buttons (F13)", async () => {
    const { api } = await openEditor({ blocks: [IMAGE] });
    // No file chosen yet: the button is aria-disabled and sends nothing.
    const submit = screen.getByRole("button", { name: "Ajouter à la page" });
    submit.focus();
    fireEvent.click(submit);
    expect(submit.getAttribute("aria-disabled")).toBe("true");
    expect(submit.hasAttribute("disabled")).toBe(false);
    expect(document.activeElement).toBe(submit);
    expect(requests(api, "/uploads")).toEqual([]);

    // Unchanged caption: nothing is sent either.
    const save = screen.getByRole("button", { name: "Enregistrer la légende du bloc 1" });
    save.focus();
    fireEvent.click(save);
    expect(save.getAttribute("aria-disabled")).toBe("true");
    expect(document.activeElement).toBe(save);
    expect(api.mock.calls.filter(([r]) => r.method === "PATCH")).toHaveLength(0);
  });

  it("saves the caption with the ETag of the page", async () => {
    const { api } = await openEditor({ blocks: [IMAGE] });

    fireEvent.change(screen.getByLabelText("Légende du bloc 1"), {
      target: { value: "Nouvelle légende" },
    });
    const save = screen.getByRole("button", { name: "Enregistrer la légende du bloc 1" });
    fireEvent.click(save);

    await waitFor(() => expect(save.getAttribute("aria-disabled")).toBe("true"));
    const patch = api.mock.calls.map(([r]) => r).find((r) => r.method === "PATCH");
    expect(patch?.headers.get("If-Match")).toBe('"v1"');
  });

  it("offers no upload on a page that cannot be edited, but still opens its files", async () => {
    await openEditor({ blocks: [IMAGE], can: { edit: false } });

    expect(screen.queryByLabelText("Fichier")).toBeNull();
    expect(screen.queryByLabelText("Légende du bloc 1")).toBeNull();
    expect(screen.getByText("Le débarcadère")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Préparer l'ouverture du fichier 1" })).toBeTruthy();
  });

  it("names the type of a file from its extension", () => {
    const wav = new File([""], "recit.WAV", { type: "audio/x-wav" });
    expect(mediaTypeOf(wav)).toBe("audio/wav");
    expect(blockTypeOf("audio/wav")).toBe("audio");
    expect(blockTypeOf("application/pdf")).toBe("pdf");
  });
});
