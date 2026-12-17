import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC, document, documentsApi, ETAG, openDocuments, ORG } from "./documentsFixtures";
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

const requests = (fetch: ReturnType<typeof serve>, method: string) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method === method);

describe("my documents (E4.7a)", () => {
  it("lists my documents, then every readable one, filtered by the API", async () => {
    const fetch = serve(documentsApi());
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    expect(await screen.findByRole("link", { name: "Mouyondzi" })).toBeTruthy();
    const list = () =>
      requests(fetch, "GET")
        .map((r) => new URL(r.url))
        .filter((url) => url.pathname === "/api/v1/documents");
    expect(list()[0]?.searchParams.get("mine")).toBe("true");
    expect(requests(fetch, "GET").at(-1)?.headers.get("X-Organization-Id")).toBe(ORG);
    await expectAccessible();

    fireEvent.change(screen.getByRole("combobox", { name: "Afficher" }), {
      target: { value: "all" },
    });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: " marché " } });
    fireEvent.click(screen.getByRole("button", { name: "Chercher" }));
    await waitFor(() => expect(list().at(-1)?.searchParams.get("q")).toBe("marché"));
    expect(list().at(-1)?.searchParams.get("mine")).toBe("false");
  });

  it("creates a document and opens it", async () => {
    const fetch = serve(
      documentsApi((request) =>
        request.method === "POST" ? json(document, 201, { ETag: ETAG }) : null,
      ),
    );
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("button", { name: "Nouveau document" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Titre" }), {
      target: { value: "Mouyondzi" },
    });
    await expectAccessible();
    fireEvent.click(screen.getByRole("button", { name: "Créer le document" }));
    expect(await screen.findByRole("heading", { name: "Mouyondzi" })).toBeTruthy();
    const post = requests(fetch, "POST")[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toMatchObject({
      title: "Mouyondzi",
      description: null,
      is_institutional: false,
    });
  });

  it("sends only the changed fields with If-Match", async () => {
    const fetch = serve(
      documentsApi((request) =>
        request.method === "PATCH"
          ? json({ ...document, description: "Un fonds" }, 200, { ETag: '"v2"' })
          : null,
      ),
    );
    const form = await openEditor();
    fireEvent.change(within(form).getByRole("textbox", { name: "Description (facultative)" }), {
      target: { value: "Un fonds" },
    });
    await expectAccessible();
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Modifications enregistrées.")).toBeTruthy();
    const patch = requests(fetch, "PATCH")[0];
    expect(patch?.url).toContain(`/documents/${DOC}`);
    expect(patch?.headers.get("If-Match")).toBe(ETAG);
    expect(await patch?.json()).toEqual({ description: "Un fonds" });
  });

  it("keeps what I typed on a 412 until I reload", async () => {
    let saved = false;
    const fetch = serve(
      documentsApi((request) => {
        if (request.method === "PATCH") {
          saved = true;
          return json({ status: 412, code: "VERSION_CONFLICT" }, 412);
        }
        return saved && request.url.endsWith(DOC)
          ? json({ ...document, title: "Titre d'un autre" }, 200, { ETag: '"v2"' })
          : null;
      }),
    );
    const form = await openEditor();
    const title = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Titre" });
    fireEvent.change(title(), { target: { value: "Mon titre" } });
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer" }));
    expect((await screen.findByRole("alert")).textContent).toContain("La vôtre n'a pas été");
    expect(title().value).toBe("Mon titre");
    expect(requests(fetch, "PATCH")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: /Recharger la version actuelle/ }));
    await waitFor(() => expect(title().value).toBe("Titre d'un autre"));
  });

  it("offers no modification when the API says I may not", async () => {
    serve(
      documentsApi((request) =>
        request.url.endsWith(DOC) ? json({ ...document, can: { update: false } }) : null,
      ),
    );
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    expect(await screen.findByRole("heading", { name: "Mouyondzi" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Modifier le document" })).toBeNull();
  });
});

async function openEditor() {
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Modifier le document" }));
  return screen.findByRole("form", { name: "Modifier le document" });
}
