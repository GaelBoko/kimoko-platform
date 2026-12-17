// "Mes documents" in the register layout (F3).
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { document, documentsApi, openDocuments } from "./documentsFixtures";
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

const listOf =
  (items: object[], next_cursor: string | null = null) =>
  (request: Request) =>
    new URL(request.url).pathname === "/api/v1/documents" ? json({ items, next_cursor }) : null;

async function open() {
  renderApp(fakeClient(signedIn()));
  await openDocuments();
}

const combobox = (name: string) => screen.getByRole("combobox", { name });

describe("register of my documents (F3)", () => {
  it("writes each document with the date of the sort in its margin", async () => {
    serve(
      documentsApi(
        listOf([
          {
            ...document,
            state: "sealed",
            internal_visibility: "restricted",
            doc_type: "Registre",
            created_at: "2020-03-05T08:00:00Z",
          },
        ]),
      ),
    );
    await open();
    const line = (await screen.findByRole("link", { name: "Mouyondzi" })).closest("li");
    expect(line?.textContent).toContain("Scellé");
    expect(line?.textContent).toContain("Registre");
    expect(line?.textContent).toContain("Accès restreint");
    expect(line?.textContent).toContain("Modifié le 1 décembre 2026");
    // My own documents: saying that I am the author would tell nothing.
    expect(line?.textContent).not.toContain("auteur");
    await expectAccessible();

    fireEvent.change(combobox("Trier par"), { target: { value: "created" } });
    await screen.findByText("Créé le 5 mars 2020");
    // Another year than the current one is written under the month.
    expect(screen.getByText("2020")).toBeTruthy();

    fireEvent.change(combobox("Afficher"), { target: { value: "all" } });
    expect(await screen.findByText("Vous en êtes l'auteur")).toBeTruthy();
  });

  it("keeps what was typed when the creation form is closed", async () => {
    serve(documentsApi());
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Nouveau document" }));
    const title = screen.getByRole<HTMLInputElement>("textbox", { name: "Titre" });
    await waitFor(() => expect(globalThis.document.activeElement).toBe(title));
    expect(screen.getByText("Saisissez un titre pour créer le document.")).toBeTruthy();
    fireEvent.change(title, { target: { value: "Carnet" } });
    fireEvent.click(screen.getByRole("radio", { name: "Accès restreint" }));
    await expectAccessible();

    fireEvent.click(screen.getByRole("button", { name: "Fermer" }));
    expect(screen.queryByRole("textbox", { name: "Titre" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Nouveau document" }));
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Titre" }).value).toBe("Carnet");
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Accès restreint" }).checked).toBe(
      true,
    );
  });

  it("clears the search and the state when nothing matches", async () => {
    serve(
      documentsApi((request) => {
        const url = new URL(request.url);
        return url.searchParams.has("q") ? json({ items: [], next_cursor: null }) : null;
      }),
    );
    await open();
    await screen.findByRole("link", { name: "Mouyondzi" });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Kinkala" } });
    fireEvent.submit(screen.getByRole("search"));
    fireEvent.click(await screen.findByRole("button", { name: "Effacer les filtres" }));
    expect(await screen.findByRole("link", { name: "Mouyondzi" })).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("");
    expect(globalThis.document.activeElement).toBe(screen.getByRole("searchbox"));
  });

  it("says who to ask when I may not read the documents, without a retry", async () => {
    serve(
      documentsApi((request) =>
        new URL(request.url).pathname === "/api/v1/documents"
          ? json({ status: 403, code: "FORBIDDEN_ACTION" }, 403)
          : null,
      ),
    );
    await open();
    expect((await screen.findByRole("alert")).textContent).toContain("Demandez l'accès");
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
    await expectAccessible();
  });

  it("keeps the list and asks again for the next page that failed", async () => {
    let down = true;
    serve(
      documentsApi((request) => {
        const url = new URL(request.url);
        if (url.pathname !== "/api/v1/documents") return null;
        if (!url.searchParams.has("cursor")) {
          return json({ items: [document], next_cursor: "c1" });
        }
        return down
          ? json({ status: 500, code: "INTERNAL" }, 500)
          : json({
              items: [{ ...document, id: `${document.id.slice(0, -1)}2`, title: "Suite" }],
              next_cursor: null,
            });
      }),
    );
    await open();
    const more = await screen.findByRole("button", { name: "Afficher plus de documents" });
    more.focus();
    fireEvent.click(more);
    const alert = await screen.findByRole("alert", undefined, { timeout: 4000 });
    expect(alert.textContent).toContain("La suite n'a pas pu être chargée.");
    expect(screen.getByRole("link", { name: "Mouyondzi" })).toBeTruthy();
    const retry = screen.getByRole("button", { name: "Réessayer" });
    await waitFor(() => expect(globalThis.document.activeElement).toBe(retry));
    down = false;
    fireEvent.click(retry);
    const next = await screen.findByRole("link", { name: "Suite" });
    expect(screen.queryByRole("alert")).toBeNull();
    await waitFor(() => expect(globalThis.document.activeElement).toBe(next));
  });
});
