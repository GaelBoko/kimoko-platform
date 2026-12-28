// E8.3 (front): reading a document in time.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { resources } from "@kimoko/i18n";
import { DOC, document, documentsApi, ETAG, page } from "./documentsFixtures";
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

const PATH = `/api/v1/documents/${DOC}/timeline`;
const archived = { ...document, state: "archived", pages: { archived: 3, drafts: 0 } };

function line(suffix: string, title: string, number: number, extra: object = {}) {
  return {
    ...page(suffix, title),
    state: "archived",
    number,
    draft_position: null,
    date: { start: `1950-0${number}-01`, end: `1950-0${number}-01`, precision: "day" },
    ...extra,
  };
}
const undated = (suffix: string, title: string, number: number, extra: object = {}) =>
  line(suffix, title, number, {
    date: { start: null, end: null, precision: "undated" },
    ...extra,
  });

type Answer = (url: URL) => Response;

function open(answer: Answer, record: object = archived) {
  const fetch = serve(
    documentsApi((request) => {
      const url = new URL(request.url);
      if (url.pathname === PATH) return answer(url);
      return url.pathname === `/api/v1/documents/${DOC}` ? json(record, 200, { ETag: ETAG }) : null;
    }),
  );
  window.history.replaceState(null, "", `/documents/${DOC}/timeline`);
  renderApp(fakeClient(signedIn()), `/documents/${DOC}/timeline`);
  return fetch;
}

const timelineCalls = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([request]) => new URL(request.url)).filter((url) => url.pathname === PATH);

const problem = (status: number, code: string, errors?: object[]) =>
  json({ status, code, ...(errors !== undefined && { errors }) }, status);

describe("read a document in time (E8.3)", () => {
  it("is reached from the document and goes back to it", async () => {
    const fetch = serve(
      documentsApi((request) => {
        const path = new URL(request.url).pathname;
        if (path === PATH) return json({ items: [], next_cursor: null });
        return path === `/api/v1/documents/${DOC}` ? json(archived, 200, { ETag: ETAG }) : null;
      }),
    );
    window.history.replaceState(null, "", `/documents/${DOC}`);
    renderApp(fakeClient(signedIn()), `/documents/${DOC}`);
    const link = await screen.findByRole("link", { name: "Lire dans le temps" });
    expect(link.className).toContain("border");
    fireEvent.click(link);
    await screen.findByRole("heading", { level: 1, name: "Lire dans le temps" });
    expect(timelineCalls(fetch)).toHaveLength(1);
    fireEvent.click(screen.getByRole("link", { name: /Retour au document/ }));
    await screen.findByRole("heading", { level: 1, name: "Mouyondzi" });
  });

  it("tells an empty document, without a period", async () => {
    open(() => json({ items: [], next_cursor: null }));
    await screen.findByText("Aucune page archivée dans ce document pour l'instant.");
    expect(screen.queryByRole("button", { name: "Effacer la période" })).toBeNull();
    await expectAccessible();
  });

  it("writes each page with its folio, date, section, author and erratum", async () => {
    open(() =>
      json({
        items: [
          line("11", "Arrivée", 1, { section_label: "Chapitre I", author_label: "Ben" }),
          line("12", "", 2, { corrects_page_id: page("11", "x").id }),
        ],
        next_cursor: null,
      }),
    );
    const first = (await screen.findByRole("link", { name: "Arrivée" })).closest("li");
    expect(first?.textContent).toContain("Page 1");
    expect(first?.textContent).toContain("1 janvier 1950");
    expect(first?.textContent).toContain("Chapitre I");
    expect(first?.textContent).toContain("Ben");
    expect(first?.querySelector("time")?.getAttribute("datetime")).toBe("1950-01-01");
    expect(first?.textContent).toContain("Scellé");
    const second = screen.getByRole("link", { name: "Page sans titre" }).closest("li");
    expect(second?.textContent).toContain("Erratum");
    // No heading between the groups when only one exists.
    expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("2 pages chargées.");
    await expectAccessible();
  });

  it("shows no seal on each line of a sealed document", async () => {
    open(() => json({ items: [line("11", "Arrivée", 1)], next_cursor: null }), {
      ...archived,
      state: "sealed",
    });
    await screen.findByRole("link", { name: "Arrivée" });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryAllByText("Scellé")).toHaveLength(0);
  });

  it("separates the undated pages as they come, over two batches", async () => {
    const fetch = open((url) =>
      url.searchParams.get("cursor") === null
        ? json({ items: [line("11", "Arrivée", 1), line("12", "Départ", 2)], next_cursor: "c1" })
        : json({ items: [undated("13", "Sans date", 3)], next_cursor: null }),
    );
    await screen.findByRole("link", { name: "Départ" });
    expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
    const more = screen.getByRole("button", { name: "Afficher la suite" });
    more.focus();
    fireEvent.click(more);
    await screen.findByRole("heading", { level: 2, name: "Pages non datées" });
    expect(screen.getByRole("heading", { level: 2, name: "Pages datées" })).toBeTruthy();
    expect(screen.getByText("Classées par numéro.")).toBeTruthy();
    const lists = screen.getAllByRole("list");
    expect(lists).toHaveLength(2);
    expect(lists[1]?.textContent).toContain("Non datée");
    expect(lists[0]?.textContent).not.toContain("Sans date");
    expect(timelineCalls(fetch)[1]?.searchParams.get("cursor")).toBe("c1");
    // End of the list: the button is gone and the focus is on the first new page.
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Afficher la suite" })).toBeNull(),
    );
    await waitFor(() => expect(globalThis.document.activeElement?.textContent).toBe("Sans date"));
    await expectAccessible();
  });

  it("sends the period, and tells when no page matches it", async () => {
    const fetch = open((url) =>
      url.searchParams.get("from") === null
        ? json({ items: [line("11", "Arrivée", 1)], next_cursor: null })
        : json({ items: [], next_cursor: null }),
    );
    await screen.findByRole("link", { name: "Arrivée" });
    fireEvent.change(screen.getByLabelText("Du"), { target: { value: "1960-01-01" } });
    fireEvent.change(screen.getByLabelText("Au"), { target: { value: "1960-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer la période" }));
    await screen.findByText("Aucune page archivée ne correspond à cette période.");
    const last = timelineCalls(fetch).at(-1);
    expect(last?.searchParams.get("from")).toBe("1960-01-01");
    expect(last?.searchParams.get("to")).toBe("1960-12-31");
    // One button only, and it takes the focus back to the first date.
    const clear = screen.getByRole("button", { name: "Effacer la période" });
    fireEvent.click(clear);
    await screen.findByRole("link", { name: "Arrivée" });
    expect((screen.getByLabelText("Du") as HTMLInputElement).value).toBe("");
    expect(globalThis.document.activeElement).toBe(screen.getByLabelText("Du"));
  });

  it("refuses a start after the end without asking the API, and keeps the list", async () => {
    const fetch = open(() => json({ items: [line("11", "Arrivée", 1)], next_cursor: null }));
    await screen.findByRole("link", { name: "Arrivée" });
    fireEvent.change(screen.getByLabelText("Du"), { target: { value: "1960-02-01" } });
    fireEvent.change(screen.getByLabelText("Au"), { target: { value: "1960-01-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer la période" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("La date de début doit précéder la date de fin.");
    const from = screen.getByLabelText("Du");
    expect(from.getAttribute("aria-invalid")).toBe("true");
    expect(globalThis.document.activeElement).toBe(from);
    expect(screen.getByRole("link", { name: "Arrivée" })).toBeTruthy();
    expect(timelineCalls(fetch)).toHaveLength(1);
    await expectAccessible();
  });

  it("starts again without the cursor when the API refuses it", async () => {
    let first = true;
    const fetch = open((url) => {
      if (url.searchParams.get("cursor") === null) {
        return json({ items: [line("11", "Arrivée", 1)], next_cursor: "c1" });
      }
      if (first) {
        first = false;
        return problem(400, "INVALID_CURSOR");
      }
      return json({ items: [], next_cursor: null });
    });
    await screen.findByRole("link", { name: "Arrivée" });
    fireEvent.click(screen.getByRole("button", { name: "Afficher la suite" }));
    await screen.findByText("La liste a changé de période. Nous repartons du début.");
    expect(await screen.findByRole("link", { name: "Arrivée" })).toBeTruthy();
    expect(timelineCalls(fetch).map((url) => url.searchParams.get("cursor"))).toEqual([
      null,
      "c1",
      null,
    ]);
  });

  it("says a refused cursor after the restart as a generic failure", async () => {
    open(() => problem(400, "INVALID_CURSOR"));
    await screen.findByText(
      "Les pages n'ont pas pu être chargées. Vérifiez la connexion, puis réessayez.",
    );
  });

  it("says a missing document, and does not offer to try again", async () => {
    open(() => problem(404, "NOT_FOUND"));
    await screen.findByText("Introuvable, ou vous n'y avez pas accès.");
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("tells the period when the API names a field, and a missing document otherwise", async () => {
    open(() => problem(422, "VALIDATION_ERROR", [{ field: "from", code: "x" }]));
    await screen.findByText("La date de début doit précéder la date de fin.");
  });

  it("is not available offline", async () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const fetch = open(() => json({ items: [], next_cursor: null }));
    const apply = await screen.findByRole("button", { name: "Appliquer la période" });
    expect(apply.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(apply);
    expect(within(screen.getByRole("main")).getByText(/hors connexion/)).toBeTruthy();
    expect(timelineCalls(fetch)).toHaveLength(0);
  });

  it("tells a failed next batch under the list, which stays", async () => {
    open((url) =>
      url.searchParams.get("cursor") === null
        ? json({ items: [line("11", "Arrivée", 1)], next_cursor: "c1" })
        : problem(503, "UNAVAILABLE"),
    );
    await screen.findByRole("link", { name: "Arrivée" });
    fireEvent.click(screen.getByRole("button", { name: "Afficher la suite" }));
    await screen.findByText("La suite n'a pas pu être chargée.", {}, { timeout: 8_000 });
    expect(screen.getByRole("link", { name: "Arrivée" })).toBeTruthy();
  });

  it("has its texts in both languages", () => {
    const fr = resources.fr.translation.timeline as Record<string, unknown>;
    const en = resources.en.translation.timeline as Record<string, unknown>;
    expect(Object.keys(en).sort()).toEqual(Object.keys(fr).sort());
  });
});
