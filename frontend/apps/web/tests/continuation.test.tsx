import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC, document, documentsApi, ETAG, openDocuments } from "./documentsFixtures";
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

const PREV = "0193a000-0000-7000-8000-0000000000a1";
const NEXT = "0193a000-0000-7000-8000-0000000000a2";
const ref = (id: string, title: string) => ({
  id,
  slug: title.toLowerCase(),
  title,
  state: "archived",
});
const patches = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method === "PATCH");

async function open() {
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
}

describe("document continuations (E8.4)", () => {
  it("lists the predecessor and every successor, each with a link", async () => {
    serve(
      documentsApi((request) =>
        request.url.endsWith(DOC)
          ? json(
              {
                ...document,
                continues: ref(PREV, "Avant"),
                followed_by: [
                  ref(NEXT, "Après"),
                  ref("0193a000-0000-7000-8000-0000000000a3", "Encore"),
                ],
              },
              200,
              { ETag: ETAG },
            )
          : null,
      ),
    );
    await open();
    const before = await screen.findByRole("region", { name: "Suite de" });
    expect(within(before).getByRole("link", { name: "Avant" }).getAttribute("href")).toContain(
      PREV,
    );
    const after = screen.getByRole("region", { name: "Suivi par" });
    expect(
      within(after)
        .getAllByRole("link")
        .map((a) => a.textContent),
    ).toEqual(["Après", "Encore"]);
    await expectAccessible();
  });

  it("shows nothing when there is no neighbour", async () => {
    serve(documentsApi());
    await open();
    await screen.findByRole("heading", { name: "Mouyondzi" });
    expect(screen.queryByRole("region", { name: "Suite de" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Suivi par" })).toBeNull();
  });

  it("says a loop is refused, in French", async () => {
    const fetch = serve(
      documentsApi((request) => {
        if (request.method === "PATCH") {
          return json(
            {
              status: 422,
              code: "VALIDATION_ERROR",
              errors: [{ field: "continues_document_id", code: "CYCLE" }],
            },
            422,
          );
        }
        if (new URL(request.url).pathname === "/api/v1/documents") {
          return json({
            items: [document, { ...document, id: PREV, title: "Avant" }],
            next_cursor: null,
          });
        }
        return null;
      }),
    );
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Modifier le document" }));
    const form = await screen.findByRole("form", { name: "Modifier le document" });
    fireEvent.change(await within(form).findByRole("combobox", { name: /Suite de/ }), {
      target: { value: PREV },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer" }));
    expect((await screen.findByRole("alert")).textContent).toContain("referme une boucle");
    expect(await patches(fetch)[0]?.json()).toEqual({ continues_document_id: PREV });
  });

  it("does not offer to change the link of a sealed document", async () => {
    serve(
      documentsApi((request) =>
        request.url.endsWith(DOC)
          ? json({ ...document, state: "sealed", can: { update: true } }, 200, { ETag: ETAG })
          : null,
      ),
    );
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Modifier le document" }));
    await screen.findByRole("form", { name: "Modifier le document" });
    expect(screen.queryByRole("combobox", { name: /Suite de/ })).toBeNull();
  });
});
