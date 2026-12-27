import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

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
const CONSENT_ID = "0193a000-0000-7000-8000-0000000000c1";

const summary = {
  id: CONSENT_ID,
  consent_type: "image_rights",
  scope: "archive_and_publish",
  valid: true,
};
const listed = (valid = true) => ({
  ...summary,
  valid,
  page_id: A.id,
  block_id: BLOCK_ID as string | null,
  subject_kind: "person",
  proof_file_id: null,
  declared_by: "0193a000-0000-7000-8000-0000000a1b2c",
  given_at: "1952-03-03",
  expires_at: null,
  revoked_at: valid ? null : "2026-12-09T10:00:00Z",
  local_contexts_label: null,
  created_at: "2026-12-09T09:00:00Z",
  subject_label: "Personne Fictive",
});

interface State {
  sensitivity: string;
  consents: ReturnType<typeof listed>[];
  names: boolean;
}

const block = (state: State) => ({
  id: BLOCK_ID,
  position: 1,
  type: "text",
  text_content: textToDoc("Le portrait"),
  text_plain: "Le portrait",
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
  sensitivity: state.sensitivity,
  sacred_archive_requested: false,
  unsourced: true,
  sources: [],
  consents: state.consents.map(({ id, consent_type, scope, valid }) => ({
    id,
    consent_type,
    scope,
    valid,
  })),
});

async function openEditor(
  state: State,
  answer: (request: Request) => Response | null = () => null,
  can = { edit: true },
) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) return json({ items: [A], next_cursor: null });
      const custom = answer(request);
      if (custom !== null) return custom;
      if (path === "/api/v1/consents" && request.method === "GET") {
        return state.names
          ? json({ items: state.consents })
          : json({ status: 403, code: "FORBIDDEN_ACTION" }, 403);
      }
      if (path !== `/api/v1/pages/${A.id}`) return null;
      return json({ ...A, can, blocks: [block(state)] }, 200, { ETag: '"v1"' });
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  await screen.findByRole("heading", { name: "Blocs de la page" });
  return fetch;
}

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const open = () =>
  fireEvent.click(screen.getByRole("button", { name: /^Sensibilité et consentements du bloc 1/ }));
const writes = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method !== "GET");

describe("sensitivity and consents of a block (F7, H-11, INV-12)", () => {
  it("summarises, then lists the consents with their names", async () => {
    await openEditor({ sensitivity: "identifiable_person", consents: [listed()], names: true });
    const toggle = screen.getByRole("button", { name: /^Sensibilité et consentements du bloc 1/ });
    expect(toggle.textContent).toContain("Personne identifiable · 1 consentement valide");
    open();
    const list = await screen.findByRole("list", { name: "Consentements du bloc 1" });
    expect(list.textContent).toContain("Personne Fictive");
    expect(list.textContent).toContain("Droit à l'image · Archivage et publication");
    expect(list.textContent).toContain("Valide");
    await expectAccessible();
  });

  it("keeps the names already read when reading them again fails", async () => {
    const state: State = { sensitivity: "none", consents: [listed()], names: true };
    const fetch = await openEditor(state);
    open();
    press("Consentements de la page");
    await screen.findByRole("list", { name: "Consentements du bloc 1" });
    const reads = () => fetch.mock.calls.filter(([r]) => r.url.includes("/consents?")).length;
    await waitFor(() => expect(reads()).toBe(2));
    state.names = false;
    act(() => {
      window.dispatchEvent(new Event("offline"));
      window.dispatchEvent(new Event("online"));
    });
    await waitFor(() => expect(reads()).toBe(4));
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
    const lists = screen.getAllByRole("list", { name: "Consentements du bloc 1" });
    expect(lists.map((list) => list.textContent?.includes("Personne Fictive"))).toEqual([true]);
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("saves the sensitivity with the If-Match of the page", async () => {
    const state: State = { sensitivity: "none", consents: [], names: true };
    const fetch = await openEditor(state, (request) => {
      if (request.method !== "PATCH") return null;
      state.sensitivity = "restricted";
      return json(block(state), 200, { ETag: '"v2"' });
    });
    open();
    const form = await screen.findByRole("form", { name: "Sensibilité du bloc 1" });
    fireEvent.change(within(form).getByLabelText("Sensibilité"), {
      target: { value: "restricted" },
    });
    expect(within(form).getByText("Ce contenu ne sera jamais publiable.")).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer la sensibilité" }));
    await screen.findByText("Sensibilité enregistrée.");
    const [sent] = writes(fetch);
    expect(sent?.headers.get("If-Match")).toBe('"v1"');
    expect(await sent?.json()).toEqual({
      sensitivity: "restricted",
      sacred_archive_requested: false,
    });
  });

  it("says that a sacred content is never published, and asks the community's request", async () => {
    await openEditor({ sensitivity: "none", consents: [], names: true });
    open();
    const form = await screen.findByRole("form", { name: "Sensibilité du bloc 1" });
    fireEvent.change(within(form).getByLabelText("Sensibilité"), { target: { value: "sacred" } });
    expect(
      within(form).getByRole("checkbox", { name: "Archivage demandé par la communauté" }),
    ).toBeTruthy();
    expect(within(form).getByRole("note").textContent).toContain("Il n'est jamais publié.");
  });

  it("asks the name, then records a consent and reads it again", async () => {
    const state: State = { sensitivity: "identifiable_person", consents: [], names: true };
    const fetch = await openEditor(state, (request) => {
      if (request.method !== "POST") return null;
      state.consents = [listed()];
      return json(summary, 201);
    });
    open();
    await screen.findByText("Aucun consentement enregistré pour ce bloc.");
    press("Enregistrer un consentement");
    const form = screen.getByRole("form", { name: "Enregistrer un consentement sur le bloc 1" });
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer le consentement" }));
    expect(within(form).getByText("Écrivez le nom.")).toBeTruthy();
    expect(writes(fetch)).toHaveLength(0);
    await expectAccessible();

    fireEvent.change(within(form).getByLabelText(/^Nom/), {
      target: { value: " Personne Fictive " },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer le consentement" }));
    const list = await screen.findByRole("list", { name: "Consentements du bloc 1" });
    expect(list.textContent).toContain("Personne Fictive");
    expect(
      screen.queryByRole("form", { name: "Enregistrer un consentement sur le bloc 1" }),
    ).toBeNull();
    // F9: the form is gone; the focus is back on its opener and the save is announced.
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: "Enregistrer un consentement" }),
      ),
    );
    expect(screen.getAllByRole("status").map((n) => n.textContent)).toContain(
      "Consentement enregistré.",
    );
    const [sent] = writes(fetch);
    expect(sent?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await sent?.json()).toEqual({
      block_id: BLOCK_ID,
      subject_kind: "person",
      subject_label: "Personne Fictive",
      consent_type: "image_rights",
      scope: "archive_and_publish",
      proof_file_id: null,
      given_at: null,
      expires_at: null,
      local_contexts_label: null,
    });
  });

  it("requires the proof of a community consent before sending anything", async () => {
    const fetch = await openEditor({
      sensitivity: "community_knowledge",
      consents: [],
      names: true,
    });
    open();
    await screen.findByText("Aucun consentement enregistré pour ce bloc.");
    press("Enregistrer un consentement");
    const form = screen.getByRole("form", { name: "Enregistrer un consentement sur le bloc 1" });
    fireEvent.click(within(form).getByRole("radio", { name: "Une communauté" }));
    expect((within(form).getByLabelText("Type de consentement") as HTMLSelectElement).value).toBe(
      "community_fpic",
    );
    expect(within(form).getByLabelText("Étiquette Local Contexts (facultative)")).toBeTruthy();
    fireEvent.change(within(form).getByLabelText(/^Nom/), {
      target: { value: "Communauté fictive" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Enregistrer le consentement" }));
    expect(within(form).getByText("Joignez la pièce du consentement communautaire.")).toBeTruthy();
    expect(writes(fetch)).toHaveLength(0);
  });

  it("revokes after a confirmation", async () => {
    const state: State = { sensitivity: "identifiable_person", consents: [listed()], names: true };
    const fetch = await openEditor(state, (request) => {
      if (!request.url.endsWith("/revoke")) return null;
      state.consents = [listed(false)];
      return json({ ...summary, valid: false });
    });
    open();
    await screen.findByRole("list", { name: "Consentements du bloc 1" });
    press("Révoquer le consentement de Personne Fictive");
    const dialog = await screen.findByRole("alertdialog", {
      name: "Révoquer le consentement de Personne Fictive ?",
    });
    expect(writes(fetch)).toHaveLength(0);
    const confirm = within(dialog).getByRole("button", { name: "Révoquer le consentement" });
    confirm.focus();
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(screen.getByRole("list", { name: "Consentements du bloc 1" }).textContent).toContain(
        "Non valide",
      ),
    );
    expect(new URL(writes(fetch)[0]?.url ?? "").pathname).toBe(
      `/api/v1/consents/${CONSENT_ID}/revoke`,
    );
    expect(screen.queryByRole("button", { name: /^Révoquer le consentement de/ })).toBeNull();
    // F9: the button that opened the dialog is gone; the focus goes to the add button.
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: "Enregistrer un consentement" }),
      ),
    );
    expect(screen.getAllByRole("status").map((n) => n.textContent)).toContain(
      "Consentement révoqué.",
    );
  });

  it("shows the consents without names when the names are not for me (403)", async () => {
    await openEditor({ sensitivity: "identifiable_person", consents: [listed()], names: false });
    open();
    expect(
      await screen.findByText("Vous ne pouvez pas lire les noms des personnes concernées."),
    ).toBeTruthy();
    const list = screen.getByRole("list", { name: "Consentements du bloc 1" });
    expect(list.textContent).not.toContain("Personne Fictive");
    expect(within(list).queryByRole("button")).toBeNull();
  });

  it("is read-only without the right to edit the page", async () => {
    await openEditor(
      { sensitivity: "identifiable_person", consents: [listed()], names: true },
      () => null,
      {
        edit: false,
      },
    );
    open();
    await screen.findByRole("list", { name: "Consentements du bloc 1" });
    expect(screen.queryByRole("button", { name: "Enregistrer un consentement" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Révoquer/ })).toBeNull();
    expect(screen.queryByRole("form", { name: "Sensibilité du bloc 1" })).toBeNull();
    expect(screen.getByText("Personne identifiable", { selector: "b" })).toBeTruthy();
  });

  describe("consents of the whole page (F11)", () => {
    const onPage = (valid = true) => ({
      ...listed(valid),
      id: "0193a000-0000-7000-8000-0000000000c2",
      block_id: null,
      subject_label: "Témoin de la page",
    });
    const openPage = () =>
      fireEvent.click(screen.getByRole("button", { name: /^Consentements de la page/ }));

    it("lists only the consents given for the page, not those of the blocks", async () => {
      await openEditor({
        sensitivity: "none",
        consents: [listed(), onPage()],
        names: true,
      });
      openPage();
      const list = await screen.findByRole("list", { name: "Consentements de la page" });
      expect(list.textContent).toContain("Témoin de la page");
      expect(list.textContent).not.toContain("Personne Fictive");
      expect(
        screen
          .getByRole("button", { name: /^Consentements de la page/ })
          .getAttribute("aria-expanded"),
      ).toBe("true");
      await expectAccessible();
    });

    it("records a consent on the page (page_id, not block_id) and says so", async () => {
      const state: State = { sensitivity: "none", consents: [], names: true };
      const fetch = await openEditor(state, (request) => {
        if (request.method !== "POST") return null;
        state.consents = [onPage()];
        return json(summary, 201);
      });
      openPage();
      await screen.findByText("Aucun consentement enregistré pour la page entière.");
      const [add] = screen.getAllByRole("button", { name: "Enregistrer un consentement" });
      fireEvent.click(add as HTMLElement);
      const form = screen.getByRole("form", { name: "Enregistrer un consentement sur la page" });
      fireEvent.change(within(form).getByLabelText(/^Nom/), {
        target: { value: "Témoin de la page" },
      });
      fireEvent.click(within(form).getByRole("button", { name: "Enregistrer le consentement" }));
      const list = await screen.findByRole("list", { name: "Consentements de la page" });
      expect(list.textContent).toContain("Témoin de la page");
      // The page is read again: a consent changes its ETag (a block write would answer 412).
      const reads = fetch.mock.calls.filter(
        ([r]) => r.method === "GET" && new URL(r.url).pathname === `/api/v1/pages/${A.id}`,
      );
      expect(reads.length).toBeGreaterThanOrEqual(2);
      const sent = await writes(fetch)[0]?.json();
      expect(sent).toMatchObject({ page_id: A.id, subject_label: "Témoin de la page" });
      expect(sent).not.toHaveProperty("block_id");
      expect(screen.getAllByRole("status").map((n) => n.textContent)).toContain(
        "Consentement enregistré.",
      );
    });

    it("revokes after a confirmation, then gives the focus back to the add button", async () => {
      const state: State = { sensitivity: "none", consents: [onPage()], names: true };
      const fetch = await openEditor(state, (request) => {
        if (!request.url.endsWith("/revoke")) return null;
        state.consents = [onPage(false)];
        return json({ ...summary, valid: false });
      });
      openPage();
      await screen.findByRole("list", { name: "Consentements de la page" });
      press("Révoquer le consentement de Témoin de la page");
      const dialog = await screen.findByRole("alertdialog");
      expect(writes(fetch)).toHaveLength(0);
      fireEvent.click(within(dialog).getByRole("button", { name: "Révoquer le consentement" }));
      await waitFor(() =>
        expect(
          screen.getByRole("list", { name: "Consentements de la page" }).textContent,
        ).toContain("Non valide"),
      );
      await waitFor(() =>
        expect(document.activeElement?.textContent).toBe("Enregistrer un consentement"),
      );
      expect(screen.getAllByRole("status").map((n) => n.textContent)).toContain(
        "Consentement révoqué.",
      );
    });

    it("hides names and offers no write when I may not manage consents or edit", async () => {
      await openEditor({ sensitivity: "none", consents: [onPage()], names: false }, () => null, {
        edit: false,
      });
      openPage();
      expect(
        await screen.findByText("Vous ne pouvez pas lire les noms des personnes concernées."),
      ).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Enregistrer un consentement" })).toBeNull();
    });
  });
});
