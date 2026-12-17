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

/** Drafts A and B; `answer` takes over the page routes. */
function workshopApi(answer: (request: Request, path: string) => Response | null = () => null) {
  return serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      const custom = answer(request, path);
      if (custom !== null) return custom;
      return path === `/api/v1/documents/${DOC}/pages`
        ? json({ items: [A, B], next_cursor: null })
        : null;
    }),
  );
}

async function openWorkshop() {
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  await screen.findByText("Page A");
}

const sent = (fetch: ReturnType<typeof serve>, method: string) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method === method);

describe("workshop (E4.7b)", () => {
  it("lists every draft, cursor after cursor", async () => {
    const fetch = workshopApi((request, path) => {
      if (!path.endsWith("/pages")) return null;
      return new URL(request.url).searchParams.get("cursor") === null
        ? json({ items: [A], next_cursor: "c1" })
        : json({ items: [B], next_cursor: null });
    });
    await openWorkshop();
    expect(await screen.findByText("Page B")).toBeTruthy();
    const first = sent(fetch, "GET").find((r) => r.url.includes("/pages?"));
    expect(new URL(first?.url ?? "").searchParams.get("state")).toBe("draft");
    await expectAccessible();
  });

  it("adds a page at the end", async () => {
    const fetch = workshopApi((request) =>
      request.method === "POST" ? json({ ...page("c3", "Page C"), can: {} }, 201) : null,
    );
    await openWorkshop();
    const title = screen.getByRole<HTMLInputElement>("textbox", {
      name: "Titre de la nouvelle page",
    });
    fireEvent.change(title, { target: { value: "Page C" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter la page" }));
    await waitFor(() => expect(title.value).toBe(""));
    const post = sent(fetch, "POST")[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toEqual({ title: "Page C", unsourced_accepted: false });
  });

  it("moves a page, naming every draft in the new order", async () => {
    const fetch = workshopApi((request) =>
      request.method === "POST" ? json({ items: [B, A] }) : null,
    );
    await openWorkshop();
    const up = screen.getByRole("button", { name: "Monter « Page A »" });
    expect(up.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(up);
    fireEvent.click(screen.getByRole("button", { name: "Descendre « Page A »" }));
    expect(await screen.findByText("« Page A » est maintenant en position 2.")).toBeTruthy();
    expect(sent(fetch, "POST")).toHaveLength(1);
    expect(await sent(fetch, "POST")[0]?.json()).toEqual({ draft_page_ids: [B.id, A.id] });
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items[0]?.textContent).toContain("Page B");
  });

  it("deletes a page with the ETag just read, after confirmation", async () => {
    const fetch = workshopApi((request, path) => {
      if (path !== `/api/v1/pages/${A.id}`) return null;
      return request.method === "DELETE"
        ? new Response(null, { status: 204 })
        : json({ ...A, can: { edit: true } }, 200, { ETag: '"a1"' });
    });
    await openWorkshop();
    fireEvent.click(screen.getByRole("button", { name: "Supprimer « Page A »" }));
    fireEvent.click(screen.getByRole("button", { name: "Supprimer la page" }));
    await waitFor(() => expect(sent(fetch, "DELETE")).toHaveLength(1));
    expect(sent(fetch, "DELETE")[0]?.headers.get("If-Match")).toBe('"a1"');
  });

  it("does not delete a page changed since it was shown", async () => {
    const fetch = workshopApi((_, path) =>
      path === `/api/v1/pages/${A.id}`
        ? json({ ...A, updated_at: "2026-12-05T09:00:00Z", can: {} }, 200, { ETag: '"a2"' })
        : null,
    );
    await openWorkshop();
    fireEvent.click(screen.getByRole("button", { name: "Supprimer « Page A »" }));
    fireEvent.click(screen.getByRole("button", { name: "Supprimer la page" }));
    expect((await screen.findByRole("alert")).textContent).toContain("entre-temps");
    expect(sent(fetch, "DELETE")).toHaveLength(0);
  });

  it("says when the API refuses to add a page", async () => {
    workshopApi((request) =>
      request.method === "POST" ? json({ status: 403, code: "FORBIDDEN_ACTION" }, 403) : null,
    );
    await openWorkshop();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter la page" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Vous n'avez pas le droit de faire cette action.",
    );
  });

  it("deletes nothing when the dialog is cancelled", async () => {
    const fetch = workshopApi();
    await openWorkshop();
    fireEvent.click(screen.getByRole("button", { name: "Supprimer « Page A »" }));
    expect(screen.getByRole("alertdialog", { name: "Supprimer « Page A » ?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sent(fetch, "DELETE")).toHaveLength(0);
  });

  it("leaves one primary action when the document form is open", async () => {
    workshopApi();
    await openWorkshop();
    const add = screen.getByRole("button", { name: "Ajouter la page" });
    expect(add.className).toContain("bg-late");
    fireEvent.click(screen.getByRole("button", { name: "Modifier le document" }));
    expect(add.className).not.toContain("bg-late");
  });

  it("says a sealed document takes no page, with its seal", async () => {
    workshopApi((_, path) =>
      path === `/api/v1/documents/${DOC}` ? json({ ...DOCUMENT, state: "sealed", can: {} }) : null,
    );
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    expect(
      await screen.findByText("Document scellé : plus aucune page ne peut y être ajoutée."),
    ).toBeTruthy();
    expect(screen.getByText("Scellé")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Ajouter la page" })).toBeNull();
  });
});
