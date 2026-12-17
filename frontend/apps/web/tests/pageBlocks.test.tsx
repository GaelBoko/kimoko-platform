import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { editableText, textToDoc } from "../src/features/documents/richText";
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

function block(id: string, text: string, content: unknown = textToDoc(text)) {
  return {
    id: `0193a000-0000-7000-8000-0000000000${id}`,
    position: 1,
    type: "text",
    text_content: content,
    text_plain: text,
    file: null,
    caption: null,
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
}

const ONE = block("b1", "Le marché");
const TWO = block("b2", "Les pirogues");

async function openEditor(
  blocks: unknown[],
  answer: (request: Request) => Response | null = () => null,
  can = { edit: true },
) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [A], next_cursor: null });
      }
      const custom = answer(request);
      if (custom !== null) return custom;
      if (path !== `/api/v1/pages/${A.id}`) return null;
      return json({ ...A, can, blocks }, 200, { ETag: '"v1"' });
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  await screen.findByRole("heading", { name: "Blocs de la page" });
  return fetch;
}

const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const writes = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method !== "GET");

describe("blocks of a page (E4.7d)", () => {
  it("adds a text block, then saves the page with the new ETag", async () => {
    const fetch = await openEditor([], (request) => {
      if (request.method === "POST") return json(ONE, 201, { ETag: '"v2"' });
      if (request.method === "PATCH") {
        return json({ ...A, title: "Neuf", can: { edit: true }, blocks: [ONE] }, 200);
      }
      return null;
    });
    type("Nouveau bloc de texte", "Le marché");
    press("Ajouter le bloc");
    expect(await screen.findByLabelText("Texte du bloc 1")).toBeTruthy();
    await expectAccessible();
    const added = writes(fetch)[0];
    expect(added?.headers.get("If-Match")).toBe('"v1"');
    expect(added?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await added?.json()).toMatchObject({ type: "text", text_content: ONE.text_content });
    expect(screen.getByLabelText<HTMLTextAreaElement>("Nouveau bloc de texte").value).toBe("");

    fireEvent.click(screen.getByRole("button", { name: /^Fiche de la page/ }));
    type("Titre", "Neuf");
    press("Enregistrer");
    await waitFor(() => expect(writes(fetch)).toHaveLength(2));
    expect(writes(fetch)[1]?.headers.get("If-Match")).toBe('"v2"');
  });

  it("moves, edits and deletes, each write with the ETag of the previous one", async () => {
    const fetch = await openEditor([ONE, TWO], (request) => {
      if (request.method === "POST") return json({ items: [TWO, ONE] }, 200, { ETag: '"v2"' });
      if (request.method === "PATCH") {
        return json(block("b2", "Les barques"), 200, { ETag: '"v3"' });
      }
      if (request.method === "DELETE") {
        return new Response(null, { status: 204, headers: { ETag: '"v4"' } });
      }
      return null;
    });
    press("Monter le bloc 2");
    await waitFor(() =>
      expect(screen.getByLabelText<HTMLTextAreaElement>("Texte du bloc 1").value).toBe(
        "Les pirogues",
      ),
    );
    type("Texte du bloc 1", "Les barques");
    press("Enregistrer le bloc 1");
    await waitFor(() => expect(writes(fetch)).toHaveLength(2));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Supprimer le bloc 2" })).toHaveProperty(
        "ariaDisabled",
        "false",
      ),
    );
    // A click focuses its button; the dialog gives the focus back to it, or to the title once gone.
    screen.getByRole("button", { name: "Supprimer le bloc 2" }).focus();
    press("Supprimer le bloc 2");
    expect(screen.getByRole("alertdialog", { name: "Supprimer le bloc 2 ?" })).toBeTruthy();
    press("Supprimer le bloc");
    await waitFor(() => expect(screen.queryByLabelText("Texte du bloc 2")).toBeNull());
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Blocs de la page"));
    expect(writes(fetch).map((r) => r.headers.get("If-Match"))).toEqual(['"v1"', '"v2"', '"v3"']);
  });

  it("keeps the focus and says what happened after an add, a move and a save (F9)", async () => {
    const fetch = await openEditor([ONE], (request) => {
      if (request.method === "POST" && request.url.endsWith(":reorder")) {
        return json({ items: [ONE] }, 200, { ETag: '"v3"' });
      }
      if (request.method === "POST") return json(TWO, 201, { ETag: '"v2"' });
      if (request.method === "PATCH") return json(block("b1", "Le port"), 200, { ETag: '"v4"' });
      return null;
    });
    const status = () => screen.getAllByRole("status").map((node) => node.textContent);
    // A: the add button turns off with the empty field; the focus goes back to the field.
    type("Nouveau bloc de texte", "Les pirogues");
    screen.getByRole("button", { name: "Ajouter le bloc" }).focus();
    press("Ajouter le bloc");
    await waitFor(() => expect(status()).toContain("Bloc 2 ajouté."));
    expect(document.activeElement).toBe(screen.getByLabelText("Nouveau bloc de texte"));
    // The button is not natively disabled while it is off: a keyboard user keeps the focus.
    expect(screen.getByRole("button", { name: "Ajouter le bloc" }).hasAttribute("disabled")).toBe(
      false,
    );
    // B: a move says where the block is now.
    press("Descendre le bloc 1");
    await waitFor(() => expect(status()).toContain("Le bloc est maintenant en position 2."));
    // C: the save button keeps the focus while it turns off.
    type("Texte du bloc 1", "Le port");
    const save = screen.getByRole("button", { name: "Enregistrer le bloc 1" });
    save.focus();
    fireEvent.click(save);
    await waitFor(() => expect(status()).toContain("Bloc 1 enregistré."));
    expect(document.activeElement).toBe(save);
    expect(save.hasAttribute("disabled")).toBe(false);
    expect(save.getAttribute("aria-disabled")).toBe("true");
    expect(writes(fetch)).toHaveLength(3);
  });

  it("deletes nothing when the dialog is cancelled", async () => {
    const fetch = await openEditor([ONE, TWO]);
    press("Supprimer le bloc 1");
    press("Annuler");
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(writes(fetch)).toHaveLength(0);
  });

  it("keeps what I typed on a 412 and offers to reload", async () => {
    await openEditor([ONE], (request) =>
      request.method === "PATCH" ? json({ status: 412, code: "VERSION_CONFLICT" }, 412) : null,
    );
    type("Texte du bloc 1", "Ma version");
    press("Enregistrer le bloc 1");
    expect((await screen.findByRole("alert")).textContent).toContain("La vôtre n'a pas été");
    expect(screen.getByLabelText<HTMLTextAreaElement>("Texte du bloc 1").value).toBe("Ma version");
    expect(screen.getByRole("button", { name: /Recharger la version actuelle/ })).toBeTruthy();
  });

  it("does not let formatted text be rewritten as plain text", async () => {
    const heading = {
      type: "doc",
      content: [
        { type: "heading", attrs: { level: 2 }, content: [{ type: "text", text: "Un titre" }] },
      ],
    };
    await openEditor([block("b3", "Un titre", heading)]);
    expect(screen.getByText("Un titre")).toBeTruthy();
    expect(screen.queryByLabelText("Texte du bloc 1")).toBeNull();
    expect(screen.getByRole("button", { name: "Supprimer le bloc 1" })).toBeTruthy();
  });

  it("offers no write when I may not edit", async () => {
    await openEditor([ONE], () => null, { edit: false });
    expect(screen.getByText("Le marché")).toBeTruthy();
    // The history of a block is a read: it stays. Every write is gone.
    expect(
      screen.queryByRole("button", {
        name: /(Monter|Descendre|Supprimer|Qualifier|Ajouter).*bloc/,
      }),
    ).toBeNull();
  });
});

describe("plain text of a block", () => {
  it("comes back identical, whatever the order of the stored keys", () => {
    const text = "Un\ndeux\n\ntrois";
    expect(editableText(textToDoc(text))).toBe(text);
    const stored = { content: [{ content: [{ text: "a", type: "text" }], type: "paragraph" }] };
    expect(editableText({ ...stored, type: "doc" })).toBe("a");
  });

  it("refuses a mark or two adjacent texts rather than flattening them", () => {
    const paragraph = (content: unknown[]) => ({
      type: "doc",
      content: [{ type: "paragraph", content }],
    });
    expect(
      editableText(paragraph([{ type: "text", text: "a", marks: [{ type: "bold" }] }])),
    ).toBeNull();
    expect(
      editableText(
        paragraph([
          { type: "text", text: "a" },
          { type: "text", text: "b" },
        ]),
      ),
    ).toBeNull();
  });
});
