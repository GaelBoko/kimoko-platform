import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { dateValues, formatPageDate, pageDate } from "../src/features/documents/pageDate";
import { DOC, documentsApi, openDocuments, page } from "./documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  hold,
  serve,
  signedIn,
} from "./support";

resetBetweenTests();

const A = page("a1", "Page A");
const detail = { ...A, can: { edit: true }, blocks: [] };

/** Opens the editor of page A; `answer` takes over `/pages/{A}`. */
async function openEditor(answer: (request: Request) => Response | null) {
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [A], next_cursor: null });
      }
      if (path !== `/api/v1/pages/${A.id}`) return null;
      return answer(request) ?? json(detail, 200, { ETag: '"a1"' });
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
  await screen.findByRole("heading", { name: "Page A" });
  openSheet();
  await screen.findByRole("form", { name: "Page A" });
  return fetch;
}

const openSheet = () => fireEvent.click(screen.getByRole("button", { name: /^Fiche de la page/ }));
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const saveButton = () => screen.getByRole("button", { name: "Enregistrer" });
const patches = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method === "PATCH");

describe("page editor (E4.7c)", () => {
  it("saves the changed fields with If-Match, the year as a period", async () => {
    const saved = { ...detail, date: { precision: "year", start: "1958-01-01", end: null } };
    const fetch = await openEditor((request) =>
      request.method === "PATCH" ? json(saved, 200, { ETag: '"a2"' }) : null,
    );
    type("Précision de la date", "year");
    expect(saveButton().getAttribute("aria-disabled")).toBe("true");
    type("Début", "1958");
    type("Section", " Chapitre 1 ");
    await expectAccessible();
    fireEvent.click(saveButton());
    await waitFor(() => expect(patches(fetch)).toHaveLength(1));
    expect(patches(fetch)[0]?.headers.get("If-Match")).toBe('"a1"');
    expect(await patches(fetch)[0]?.json()).toEqual({
      section_label: "Chapitre 1",
      date: { precision: "year", start: "1958-01-01", end: null },
    });
  });

  it("keeps what I typed on a 412 until I reload", async () => {
    let conflict = false;
    await openEditor((request) => {
      if (request.method === "PATCH") {
        conflict = true;
        return json({ status: 412, code: "VERSION_CONFLICT" }, 412);
      }
      return conflict ? json({ ...detail, title: "Titre d'un autre" }, 200) : null;
    });
    type("Titre", "Mon titre");
    fireEvent.click(saveButton());
    expect((await screen.findByRole("alert")).textContent).toContain("La vôtre n'a pas été");
    expect(screen.getByLabelText<HTMLInputElement>("Titre").value).toBe("Mon titre");
    fireEvent.click(screen.getByRole("button", { name: /Recharger la version actuelle/ }));
    await waitFor(() =>
      expect(screen.getByLabelText<HTMLInputElement>("Titre").value).toBe("Titre d'un autre"),
    );
  });

  it("keeps the focus on « Enregistrer » while saving (F13)", async () => {
    const fetch = await openEditor(() => null);
    // The sheet moves the focus to its first field on the next frame: wait for it, so that it cannot
    // land after a test has put the focus elsewhere (slow machine).
    await waitFor(() => expect(document.activeElement?.tagName).toBe("INPUT"));
    hold(fetch, "PATCH");
    const save = saveButton();
    save.focus();
    fireEvent.click(save);
    expect(patches(fetch)).toHaveLength(0);
    type("Section", "Chapitre 1");
    // The sheet moves the focus to its first field when it opens: take it back.
    save.focus();
    fireEvent.click(save);
    await waitFor(() => expect(save.getAttribute("aria-disabled")).toBe("true"));
    fireEvent.click(save);
    expect(patches(fetch)).toHaveLength(1);
    expect(save.hasAttribute("disabled")).toBe(false);
    expect(document.activeElement).toBe(save);
    expect(screen.getByText("Envoi en cours…").getAttribute("role")).toBe("status");
  });

  it("is read-only when the API says I may not edit", async () => {
    await openEditor(() => json({ ...detail, can: { edit: false } }));
    expect(screen.getByText("Vous pouvez lire cette page, pas la modifier.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
  });
});

describe("page sheet (F5)", () => {
  it("is folded, tells the page, and gives the primary action to « Enregistrer » when open", async () => {
    const dated = { ...detail, section_label: "Premier carnet", author_label: "Témoin fictif" };
    serve(
      documentsApi((request) => {
        const path = new URL(request.url).pathname;
        if (path === `/api/v1/documents/${DOC}/pages`) {
          return json({ items: [A], next_cursor: null });
        }
        return path === `/api/v1/pages/${A.id}` ? json(dated, 200, { ETag: '"a1"' }) : null;
      }),
    );
    renderApp(fakeClient(signedIn()));
    await openDocuments();
    fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
    fireEvent.click(await screen.findByRole("link", { name: "Modifier « Page A »" }));
    const toggle = await screen.findByRole("button", { name: /^Fiche de la page/ });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(toggle.textContent).toContain("Non datée · Premier carnet · Témoin fictif");
    expect(screen.queryByRole("form", { name: "Page A" })).toBeNull();
    const add = screen.getByRole("button", { name: "Ajouter le bloc" });
    expect(add.className).toContain("bg-late");

    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("form", { name: "Page A" })).toBeTruthy();
    expect(add.className).not.toContain("bg-late");
    expect(saveButton().className).toContain("bg-late");
    await expectAccessible();
  });
});

describe("page date", () => {
  it("turns what is typed into the first and last days of the periods", () => {
    const body = (precision: "month" | "year" | "decade", start: string, end = "") =>
      pageDate({ precision, start, end });
    expect(body("month", "1958-02", "1960-02")).toEqual({
      precision: "month",
      start: "1958-02-01",
      end: "1960-02-29",
    });
    expect(body("decade", "1955")).toEqual({ precision: "decade", start: "1950-01-01", end: null });
    expect(body("year", "1958", "1957")).toBeNull();
    expect(body("month", "1958-13")).toBeNull();
    expect(body("year", "58")).toBeNull();
  });

  it("reads a stored date back at its precision", () => {
    const year = { precision: "year", start: "1958-01-01", end: "1958-12-31" } as const;
    expect(dateValues(year)).toEqual({ precision: "year", start: "1958", end: "" });
    const decade = { precision: "decade", start: "1950-01-01", end: "1959-12-31" } as const;
    const words = (value: string) => `années ${value}`;
    expect(formatPageDate(decade, "fr", words)).toBe("années 1950");
    const day = { precision: "day", start: "1958-03-07", end: null } as const;
    expect(formatPageDate(day, "fr", words)).toBe("7 mars 1958");
  });
});
