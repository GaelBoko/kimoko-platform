import { fireEvent, screen, waitFor, within } from "@testing-library/react";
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

const block = (status = "hypothesis", level = "proposed") => ({
  id: BLOCK_ID,
  position: 1,
  type: "text",
  text_content: textToDoc("Le marché"),
  text_plain: "Le marché",
  file: null,
  caption: null,
  language: "fr",
  trust: {
    status,
    origin: "human",
    validation_level: level,
    validated_by: null,
    validated_at: null,
  },
  sensitivity: "none",
  sacred_archive_requested: false,
  unsourced: true,
  sources: [],
  consents: [],
});

const change = (
  id: string,
  field: string,
  from: string | null,
  to: string,
  reason: string,
  at: string,
) => ({
  id,
  field,
  old_value: from,
  new_value: to,
  reason,
  changed_by: "0193a000-0000-7000-8000-0000000a1b2c",
  changed_at: at,
});

/** `current` is what the page says now; a POST on /trust may change it through `onTrust`. */
async function openEditor(
  state: { current: ReturnType<typeof block> },
  onTrust: (request: Request) => Response,
  can = { edit: true },
  history: unknown[] = [],
) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) return json({ items: [A], next_cursor: null });
      if (path === `/api/v1/blocks/${BLOCK_ID}/trust`) return onTrust(request);
      if (path === `/api/v1/blocks/${BLOCK_ID}/trust-history`) return json({ items: history });
      if (path !== `/api/v1/pages/${A.id}`) return null;
      return json({ ...A, can, blocks: [state.current] }, 200, { ETag: '"v2"' });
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
const trustCalls = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method === "POST");
const badges = () =>
  screen.getByRole("list", { name: "Statut, origine et validation" }).textContent;

describe("qualify a block (F6, R19, H-35)", () => {
  it("asks for the reason, then changes the status and reads the page again", async () => {
    const state = { current: block() };
    const fetch = await openEditor(state, () => {
      state.current = block("interpretation");
      return json({ block_id: BLOCK_ID, trust: state.current.trust, status_change_ids: ["x"] });
    });
    expect(badges()).toContain("Statut Hypothèse");
    press("Qualifier le bloc 1");
    const form = screen.getByRole("form", { name: "Qualifier le bloc 1" });
    expect(within(form).queryByRole("radio", { name: "Validé" })).toBeNull();
    expect(document.activeElement).toBe(
      within(form).getByRole("radio", { name: "Fait documenté" }),
    );
    await expectAccessible();

    fireEvent.click(within(form).getByRole("radio", { name: "Interprétation" }));
    press("Enregistrer la qualification");
    expect(screen.getByText("Écrivez la raison du changement.")).toBeTruthy();
    expect(document.activeElement).toBe(within(form).getByLabelText("Raison (obligatoire)"));
    expect(trustCalls(fetch)).toHaveLength(0);

    fireEvent.change(within(form).getByLabelText("Raison (obligatoire)"), {
      target: { value: "  Témoignage non corroboré " },
    });
    press("Enregistrer la qualification");

    await screen.findByText("Qualification enregistrée.");
    expect(badges()).toContain("Statut Interprétation");
    expect(screen.queryByRole("form", { name: "Qualifier le bloc 1" })).toBeNull();
    const [sent] = trustCalls(fetch);
    expect(sent?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await sent?.json()).toEqual({
      status: "interpretation",
      reason: "Témoignage non corroboré",
    });
  });

  it("asks to confirm an examination, then locks the status", async () => {
    const state = { current: block() };
    const fetch = await openEditor(state, () => {
      state.current = block("hypothesis", "under_review");
      return json({ block_id: BLOCK_ID, trust: state.current.trust, status_change_ids: ["x"] });
    });
    press("Qualifier le bloc 1");
    press("Demander un examen");
    expect(screen.getByText("Écrivez la raison du changement.")).toBeTruthy();
    expect(screen.queryByRole("alertdialog")).toBeNull();

    fireEvent.change(screen.getByLabelText("Raison (obligatoire)"), {
      target: { value: "À relire" },
    });
    press("Demander un examen");
    const dialog = await screen.findByRole("alertdialog", {
      name: "Demander l'examen du bloc 1 ?",
    });
    expect(trustCalls(fetch)).toHaveLength(0);
    const confirm = within(dialog).getByRole("button", { name: "Demander l'examen" });
    confirm.focus();
    fireEvent.click(confirm);

    await screen.findByText("Qualification enregistrée.");
    expect(badges()).toContain("Validation En examen");
    expect(await trustCalls(fetch)[0]?.json()).toEqual({
      validation_level: "under_review",
      reason: "À relire",
    });
    press("Qualifier le bloc 1");
    const form = screen.getByRole("form", { name: "Qualifier le bloc 1" });
    expect(within(form).getByRole("note").textContent).toContain("« En examen »");
    expect(within(form).queryByRole("radio")).toBeNull();
    expect(within(form).queryByRole("button", { name: "Enregistrer la qualification" })).toBeNull();
    await expectAccessible();
  });

  it("says why the status is refused when the block is under review elsewhere (403)", async () => {
    const state = { current: block() };
    await openEditor(state, () => {
      state.current = block("hypothesis", "under_review");
      return json({ status: 403, code: "FORBIDDEN_ACTION" }, 403);
    });
    press("Qualifier le bloc 1");
    fireEvent.click(screen.getByRole("radio", { name: "Idée émergente" }));
    fireEvent.change(screen.getByLabelText("Raison (obligatoire)"), {
      target: { value: "Requalifié" },
    });
    press("Enregistrer la qualification");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("seul un archiviste peut changer son statut");
    expect(badges()).toContain("Validation En examen");
  });

  it("does not offer « validé » and explains a refused transition", async () => {
    const state = { current: block() };
    await openEditor(state, () =>
      json({ status: 403, code: "VALIDATION_TRANSITION_FORBIDDEN" }, 403),
    );
    press("Qualifier le bloc 1");
    fireEvent.change(screen.getByLabelText("Raison (obligatoire)"), {
      target: { value: "Je confirme" },
    });
    press("Demander un examen");
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Demander l'examen",
      }),
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Seul un archiviste peut valider",
    );
  });

  it("explains a refusal of right, and a documented fact without archived source", async () => {
    const state = { current: block() };
    let code = "FORBIDDEN_ACTION";
    await openEditor(state, () =>
      json({ status: 403, code }, code === "FORBIDDEN_ACTION" ? 403 : 422),
    );
    press("Qualifier le bloc 1");
    fireEvent.click(screen.getByRole("radio", { name: "Fait documenté" }));
    fireEvent.change(screen.getByLabelText("Raison (obligatoire)"), {
      target: { value: "Requalifié" },
    });
    press("Enregistrer la qualification");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Vous n'avez pas le droit de qualifier ce bloc.",
    );
    code = "DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE";
    fireEvent.change(screen.getByLabelText("Raison (obligatoire)"), {
      target: { value: "Encore" },
    });
    press("Enregistrer la qualification");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("page archivée"));
  });

  it("reads the history with its reasons, the most recent first", async () => {
    const state = { current: block() };
    await openEditor(state, () => json({}), { edit: true }, [
      change("1", "status", null, "hypothesis", "Création", "2026-12-09T10:12:00Z"),
      change(
        "3",
        "validation_level",
        "under_review",
        "proposed",
        "content_changed",
        "2026-12-09T11:05:00Z",
      ),
      change(
        "2",
        "status",
        "hypothesis",
        "interpretation",
        "Témoignage non corroboré",
        "2026-12-09T10:31:00Z",
      ),
    ]);
    press("Historique de la qualification du bloc 1");
    const list = await screen.findByRole("list", { name: "Historique du bloc 1" });
    const items = within(list)
      .getAllByRole("listitem")
      .map((item) => item.textContent ?? "");
    expect(items[0]).toContain("Validation : En examen → Proposé");
    expect(items[0]).toContain("Le contenu a été modifié après l'examen.");
    expect(items[1]).toContain("Statut : Hypothèse → Interprétation");
    expect(items[1]).toContain("Témoignage non corroboré");
    expect(items[2]).toContain("Statut : — → Hypothèse");
    expect(screen.getByText("3 changements")).toBeTruthy();
    await expectAccessible();
  });

  it("is read-only without the right to edit the page: history only", async () => {
    const state = { current: block() };
    await openEditor(state, () => json({}), { edit: false });
    expect(screen.queryByRole("button", { name: "Qualifier le bloc 1" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Historique de la qualification du bloc 1" }),
    ).toBeTruthy();
  });
});
