import { Citation, ContentBadges } from "@kimoko/ui";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { textToDoc } from "../src/features/documents/richText";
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
const BLOCK_ID = "0193a000-0000-7000-8000-0000000000b1";
const SOURCE = {
  id: "0193a000-0000-7000-8000-0000000000e1",
  source_type: "oral_source",
  type_confirmed: false,
  reference_text: "Entretien fictif, 1952",
  url: null,
  csl_json: null,
  archived_page: null,
  archived_page_hidden: false,
  author_identified: null,
  date_known: null,
};
const CITED = { ...SOURCE, locator: "à 12 min" };

const block = (sources: unknown[] = []) => ({
  id: BLOCK_ID,
  position: 1,
  type: "text",
  text_content: textToDoc("Le marché"),
  text_plain: "Le marché",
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
  unsourced: sources.length === 0,
  sources,
  consents: [],
});

async function openEditor(
  sources: unknown[] = [],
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
      return json({ ...A, can, blocks: [block(sources)] }, 200, { ETag: '"v1"' });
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

describe("trust and sources of a block (E4.7f)", () => {
  it("shows status, origin, validation and « Non sourcé », then cites a new source", async () => {
    const fetch = await openEditor([], (request) =>
      request.method === "POST" ? json(CITED, 201, { ETag: '"v2"' }) : null,
    );
    const badges = screen.getByRole("list", { name: "Statut, origine et validation" });
    expect(badges.textContent).toContain("Statut Fait documenté");
    expect(badges.textContent).toContain("Origine Humaine");
    expect(badges.textContent).toContain("Validation Proposé");
    expect(screen.getByText("Non sourcé")).toBeTruthy();

    press("Ajouter une source au bloc 1");
    press("Citer cette source");
    expect(screen.getByText("Choisissez un type.")).toBeTruthy();
    expect(screen.getByText("Écrivez la référence.")).toBeTruthy();
    expect(writes(fetch)).toHaveLength(0);
    await expectAccessible();

    type("Type de source", "oral_source");
    type("Référence", "  Entretien fictif, 1952 ");
    type("Emplacement dans la source (facultatif)", "à 12 min");
    press("Citer cette source");

    const list = await screen.findByRole("list", { name: "Sources du bloc 1" });
    expect(within(list).getByText("Entretien fictif, 1952")).toBeTruthy();
    expect(list.textContent).toContain("type à confirmer par un archiviste · à 12 min");
    expect(screen.queryByText("Non sourcé")).toBeNull();
    expect(screen.queryByRole("form", { name: "Ajouter une source au bloc 1" })).toBeNull();
    expect(screen.getAllByRole("status").map((n) => n.textContent)).toContain("Source ajoutée.");

    const sent = writes(fetch)[0];
    expect(new URL(sent?.url ?? "").pathname).toBe(`/api/v1/blocks/${BLOCK_ID}/sources`);
    expect(sent?.headers.get("If-Match")).toBe('"v1"');
    expect(sent?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await sent?.json()).toEqual({
      source: {
        source_type: "oral_source",
        reference_text: "Entretien fictif, 1952",
        url: null,
        author_identified: null,
        date_known: null,
      },
      locator: "à 12 min",
    });
  });

  it("reuses a source found, and says when it is already cited", async () => {
    const fetch = await openEditor([], (request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/v1/sources") return json({ items: [SOURCE], next_cursor: null });
      if (request.method !== "POST") return null;
      const errors = [{ field: "source_id", code: "ALREADY_LINKED", message: "" }];
      return json({ status: 422, code: "VALIDATION_ERROR", errors }, 422);
    });
    press("Ajouter une source au bloc 1");
    fireEvent.click(screen.getByLabelText("Reprendre une source"));
    fireEvent.click(await screen.findByRole("radio", { name: /Entretien fictif/ }));
    press("Citer cette source");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Cette source est déjà citée dans ce bloc.",
    );
    expect(await writes(fetch)[0]?.json()).toEqual({ source_id: SOURCE.id, locator: null });
  });

  it("removes a source, then shows the block as the server now has it", async () => {
    let removed = false;
    const examined = block([CITED]);
    examined.trust.validation_level = "under_review";
    const fetch = await openEditor([CITED], (request) => {
      if (request.method === "DELETE") {
        removed = true;
        return new Response(null, { status: 204, headers: { ETag: '"v2"' } });
      }
      if (new URL(request.url).pathname !== `/api/v1/pages/${A.id}`) return null;
      const blocks = [removed ? block() : examined];
      return json({ ...A, can: { edit: true }, blocks }, 200, { ETag: removed ? '"v9"' : '"v1"' });
    });
    expect(screen.getByText("En examen")).toBeTruthy();
    press("Retirer la source 1 du bloc 1");
    await waitFor(() => expect(screen.getByText("Non sourcé")).toBeTruthy());
    // F9: the button of the removed source is gone; the focus and a status take over.
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Ajouter une source au bloc 1" }),
    );
    expect(screen.getAllByRole("status").map((n) => n.textContent)).toContain("Source retirée.");
    expect(screen.getByText("Proposé")).toBeTruthy();
    expect(writes(fetch)[0]?.headers.get("If-Match")).toBe('"v1"');

    // The next write presents the ETag of the removal, not the one of the read.
    fireEvent.click(screen.getByRole("button", { name: /^Fiche de la page/ }));
    type("Titre", "Neuf");
    press("Enregistrer");
    await waitFor(() => expect(writes(fetch)).toHaveLength(2));
    expect(writes(fetch)[1]?.headers.get("If-Match")).toBe('"v2"');
  });

  it("offers to reload on a 412", async () => {
    await openEditor([CITED], (request) =>
      request.method === "DELETE" ? json({ status: 412, code: "VERSION_CONFLICT" }, 412) : null,
    );
    press("Retirer la source 1 du bloc 1");
    expect(await screen.findByRole("button", { name: /Recharger la version/ })).toBeTruthy();
    expect(screen.getByText("Entretien fictif, 1952")).toBeTruthy();
  });

  it("shows the sources without any write when I may not edit", async () => {
    await openEditor([CITED], () => null, { edit: false });
    expect(screen.getByText("Entretien fictif, 1952")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /source/ })).toBeNull();
  });
});

describe("trust components", () => {
  it("name a contested content in words, not by colour alone", () => {
    render(<ContentBadges status="hypothesis" origin="human_ai" validation="contested" />);
    const text = screen.getByRole("list").textContent;
    expect(text).toContain("Statut Hypothèse");
    expect(text).toContain("Origine Humaine et IA");
    expect(text).toContain("Validation Contesté");
  });

  it("copies a stable reference", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<Citation identifier="musee/mouyondzi/p/3" />);
    press("Citer");
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Référence copiée."));
    expect(writeText).toHaveBeenCalledWith("musee/mouyondzi/p/3");
  });
});
