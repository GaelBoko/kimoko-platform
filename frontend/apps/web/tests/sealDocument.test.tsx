// E8.1: sealing a document from its detail (P6).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { resources } from "@kimoko/i18n";
import { SEAL_ERRORS } from "../src/features/documents/SealDocument";
import { DOC, document, documentsApi, ETAG } from "./documentsFixtures";
import { problem } from "./importsFixtures";
import {
  expectAccessible,
  fakeClient,
  hold,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "./support";

resetBetweenTests();

const archived = { ...document, state: "archived", pages: { archived: 2, drafts: 0 } };
const sealable = { ...archived, can: { update: true, seal: true, archive_pages: true } };
const PHRASE = "SCELLER mouyondzi";

function open(
  record: Record<string, unknown>,
  answer: (request: Request, path: string) => Response | null = () => null,
) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      const custom = answer(request, path);
      if (custom !== null) return custom;
      return path === `/api/v1/documents/${DOC}` ? json(record, 200, { ETag: ETAG }) : null;
    }),
  );
  window.history.replaceState(null, "", `/documents/${DOC}`);
  renderApp(fakeClient(signedIn()), `/documents/${DOC}`);
  return fetch;
}

const seals = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls
    .map(([request]) => request)
    .filter((r) => r.method === "POST" && new URL(r.url).pathname.endsWith("/seal"));

async function openDialog(answer?: (request: Request, path: string) => Response | null) {
  const fetch = open(sealable, answer);
  fireEvent.click(await screen.findByRole("button", { name: "Sceller le document…" }));
  return { fetch, dialog: within(await screen.findByRole("alertdialog")) };
}

describe("seal a document (E8.1)", () => {
  it("is offered only with can.seal", async () => {
    open(archived);
    await screen.findByRole("heading", { name: "Mouyondzi" });
    expect(screen.queryByRole("button", { name: "Sceller le document…" })).toBeNull();
  });

  it("warns that no page can be added, an erratum included", async () => {
    const { dialog } = await openDialog();
    expect(dialog.getByText(/pas même un erratum/)).toBeTruthy();
    await expectAccessible();
  });

  it("asks for the exact phrase, then seals with a key and refreshes the document", async () => {
    let sealedNow = false;
    const { fetch, dialog } = await openDialog((request, path) => {
      if (path === `/api/v1/documents/${DOC}` && sealedNow) {
        return json({ ...archived, state: "sealed", can: { update: true, seal: false } });
      }
      if (request.method === "POST" && path.endsWith("/seal")) {
        sealedNow = true;
        return json({
          id: DOC,
          state: "sealed",
          sealed_at: "2026-12-19T09:00:00Z",
          sealed_by: { id: "u", display_name: "Auteur Dev" },
          page_count: 2,
        });
      }
      return null;
    });
    const confirm = dialog.getByRole("button", { name: "Sceller définitivement" });
    expect(dialog.getByLabelText(`Pour confirmer, saisissez « ${PHRASE} »`)).toBeTruthy();
    for (const wrong of ["", "SCELLER", "sceller mouyondzi", "SCELLER autre"]) {
      fireEvent.change(dialog.getByRole("textbox"), { target: { value: wrong } });
      expect(confirm.getAttribute("aria-disabled")).toBe("true");
      fireEvent.click(confirm);
    }
    expect(seals(fetch)).toHaveLength(0);
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: PHRASE } });
    expect(confirm.getAttribute("aria-disabled")).toBe("false");
    fireEvent.click(confirm);
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    const post = seals(fetch)[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toEqual({ confirmation: PHRASE });
    expect(await screen.findByText(/plus aucune page ne peut y être ajoutée/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sceller le document…" })).toBeNull();
  });

  it("does not send twice while the answer is awaited", async () => {
    const { fetch, dialog } = await openDialog();
    hold(fetch, "POST");
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: PHRASE } });
    const confirm = dialog.getByRole("button", { name: "Sceller définitivement" });
    fireEvent.click(confirm);
    await waitFor(() => expect(seals(fetch)).toHaveLength(1));
    // The mutation is pending: a second click is ignored.
    await waitFor(() => expect(confirm.getAttribute("aria-disabled")).toBe("true"));
    fireEvent.click(confirm);
    expect(seals(fetch)).toHaveLength(1);
  });

  it("lists the drafts that stand in the way, as links to their pages", async () => {
    const ids = ["0193a000-0000-7000-8000-0000000000a1", "0193a000-0000-7000-8000-0000000000a2"];
    const { dialog } = await openDialog((request) =>
      request.method === "POST"
        ? problem(409, "DRAFT_PAGES_REMAIN", { draft_page_ids: ids })
        : null,
    );
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: PHRASE } });
    fireEvent.click(dialog.getByRole("button", { name: "Sceller définitivement" }));
    const list = await dialog.findByRole("list", { name: "Pages en construction" });
    const links = within(list).getAllByRole("link");
    expect(links.map((link) => link.getAttribute("href"))).toEqual(ids.map((id) => `/pages/${id}`));
    expect(dialog.getByRole("alert").textContent).toContain("Archivez ou supprimez");
  });

  it.each([
    ["SEAL_CONFIRMATION_INVALID", 422, "ne correspond pas"],
    ["NO_ARCHIVED_PAGE", 409, "aucune page archivée"],
    ["IMPORT_IN_PROGRESS", 409, "import est en cours"],
    ["DOCUMENT_SEALED", 409, "déjà scellé"],
    ["FORBIDDEN_ACTION", 403, "pas le droit"],
  ])("tells %s and stays open", async (code, status, text) => {
    const { dialog } = await openDialog((request) =>
      request.method === "POST" ? problem(status, code) : null,
    );
    fireEvent.change(dialog.getByRole("textbox"), { target: { value: PHRASE } });
    fireEvent.click(dialog.getByRole("button", { name: "Sceller définitivement" }));
    expect((await dialog.findByRole("alert")).textContent).toContain(text);
    expect(screen.getByRole("alertdialog")).toBeTruthy();
  });

  it("has a message in French and in English for every refusal", () => {
    for (const language of ["fr", "en"] as const) {
      const errors = resources[language].translation.sealDocument.errors as Record<string, string>;
      for (const code of [...SEAL_ERRORS, "NOT_FOUND", "generic"])
        expect(errors[code]).toBeTruthy();
    }
  });

  it("is not offered offline", async () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const fetch = open(sealable);
    const button = await screen.findByRole("button", { name: "Sceller le document…" });
    expect(button.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(button);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(seals(fetch)).toHaveLength(0);
    expect(within(screen.getByRole("main")).getByText(/hors connexion/)).toBeTruthy();
  });
});
