// F13: a button that is busy or not ready stays focusable (aria-disabled), ignores the click
// through a guard and the screen reader hears what is going on.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC, document, documentsApi, ETAG, openDocuments, page } from "./documentsFixtures";
import { fakeClient, json, renderApp, resetBetweenTests, serve, signedIn } from "./support";

resetBetweenTests();

const A = page("a1", "Page A");

/** `serve`, but the requests of `method` never get an answer: the button stays busy. */
function hanging(method: string, api = documentsApi()) {
  const fetch = serve(api);
  fetch.mockImplementation((request: Request) =>
    request.method === method
      ? new Promise<Response>(() => undefined)
      : Promise.resolve(api(request)),
  );
  return fetch;
}
const count = (fetch: ReturnType<typeof serve>, method: string) =>
  fetch.mock.calls.filter(([r]) => r.method === method).length;

/** Focus, click and check that the button kept the focus and is only aria-disabled. */
function press(button: HTMLElement) {
  button.focus();
  fireEvent.click(button);
}
async function expectBusy(button: HTMLElement) {
  await waitFor(() => expect(button.getAttribute("aria-disabled")).toBe("true"));
  expect(button.hasAttribute("disabled")).toBe(false);
  expect(document_.activeElement).toBe(button);
}
const document_ = globalThis.document;

describe("aria-disabled instead of disabled (F13)", () => {
  it("create form: keeps the focus while sending, one request, announces it", async () => {
    const fetch = hanging("POST");
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("button", { name: "Nouveau document" }));
    const submit = screen.getByRole("button", { name: "Créer le document" });
    // Empty title: the button is aria-disabled and a click does nothing.
    expect(submit.getAttribute("aria-disabled")).toBe("true");
    press(submit);
    expect(count(fetch, "POST")).toBe(0);
    fireEvent.change(screen.getByRole("textbox", { name: "Titre" }), { target: { value: "X" } });
    expect(submit.getAttribute("aria-disabled")).toBe("false");
    press(submit);
    await expectBusy(submit);
    press(submit);
    expect(count(fetch, "POST")).toBe(1);
    expect(screen.getByText("Envoi en cours…").getAttribute("role")).toBe("status");
  });

  it("edit form: keeps the focus while saving", async () => {
    const fetch = hanging("PATCH");
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    fireEvent.click(await screen.findByRole("button", { name: "Modifier le document" }));
    const form = await screen.findByRole("form", { name: "Modifier le document" });
    const save = within(form).getByRole("button", { name: "Enregistrer" });
    press(save);
    expect(count(fetch, "PATCH")).toBe(0);
    fireEvent.change(within(form).getByRole("textbox", { name: "Description (facultative)" }), {
      target: { value: "Un fonds" },
    });
    press(save);
    await expectBusy(save);
    press(save);
    expect(count(fetch, "PATCH")).toBe(1);
    expect(within(form).getByText("Envoi en cours…").getAttribute("role")).toBe("status");
  });

  it("workshop: the add button keeps the focus while sending", async () => {
    const api = documentsApi((request) => {
      const path = new URL(request.url).pathname;
      return path === `/api/v1/documents/${DOC}/pages` && request.method === "GET"
        ? json({ items: [A], next_cursor: null })
        : null;
    });
    const fetch = hanging("POST", api);
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    await screen.findByText("Page A");
    fireEvent.change(screen.getByRole("textbox", { name: "Titre de la nouvelle page" }), {
      target: { value: "Page C" },
    });
    const add = screen.getByRole("button", { name: "Ajouter la page" });
    press(add);
    await expectBusy(add);
    press(add);
    expect(count(fetch, "POST")).toBe(1);
    await waitFor(() => expect(screen.getByText("Envoi en cours…")).toBeTruthy());
  });
});

void document;
void ETAG;
