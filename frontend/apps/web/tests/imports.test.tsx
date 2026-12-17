// E7.4: the import screen, on fictitious data (no endpoint yet).
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { resources } from "@kimoko/i18n";
import { ImportScreen } from "../src/features/imports/ImportScreen";
import { IMPORT_ERROR_CODES, importErrorKey } from "../src/features/imports/importErrors";
import { IMPORT_STATES, type ImportView } from "../src/features/imports/model";
import { importIn, reviewPage } from "./importsFixtures";
import { expectAccessible, resetBetweenTests } from "./support";

resetBetweenTests();

function open(job: ImportView) {
  const actions = { onSavePage: vi.fn(), onAccept: vi.fn(), onReject: vi.fn() };
  render(<ImportScreen job={job} {...actions} />);
  return actions;
}

afterEach(() => vi.unstubAllGlobals());

describe("states", () => {
  it.each(IMPORT_STATES.filter((state) => state !== "awaiting_review"))(
    "says what an import in %s is doing",
    (state) => {
      open(importIn(state, { errorCode: state === "failed" ? "encrypted" : null }));
      const text = (screen.queryByRole("status") ?? screen.getByRole("alert")).textContent ?? "";
      expect(text).not.toMatch(/imports\./);
      expect(text.length).toBeGreaterThan(10);
    },
  );

  it("shows an indeterminate progress while converting", () => {
    open(importIn("converting"));
    const bar = screen.getByRole("progressbar");
    expect(bar.hasAttribute("value")).toBe(false);
    expect(screen.getByRole("status").textContent).toMatch(/plusieurs minutes/);
  });

  it("counts the pages archived while accepting", () => {
    open(importIn("accepting", { archived: 4, total: 12 }));
    expect(screen.getByRole("status").textContent).toContain("4 sur 12");
  });

  it("tells a failed import is final and a new one is to be created", () => {
    open(importIn("failed", { errorCode: "timeout" }));
    expect(screen.getByRole("alert").textContent).toContain("trop de temps");
    expect(screen.getByRole("alert").textContent).toContain("nouvel import");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("is accessible while failed and converting", async () => {
    open(importIn("converting"));
    await expectAccessible();
  });
});

describe("error codes", () => {
  it.each(IMPORT_ERROR_CODES)("%s has a message in French and in English", (code) => {
    expect(importErrorKey(code)).toBe(`imports.errors.${code}`);
    for (const language of ["fr", "en"] as const) {
      const errors = resources[language].translation.imports.errors as Record<string, string>;
      expect(errors[code]).toBeTruthy();
      expect(errors[code]).not.toBe(errors.generic);
    }
  });

  it("falls back to a generic message for an unknown code, never showing it", () => {
    open(importIn("failed", { errorCode: "virus_found:/secret/report.docx" }));
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("n’a pas pu être importé");
    expect(alert.textContent).not.toContain("secret");
    expect(importErrorKey(null)).toBe("imports.errors.generic");
  });
});

describe("review", () => {
  it("lists the pages and counts those reviewed", () => {
    open(
      importIn("awaiting_review", {
        pages: [reviewPage(1, { reviewed: true }), reviewPage(2), reviewPage(3)],
      }),
    );
    const grid = screen.getByRole("list", { name: "Pages à relire" });
    expect(within(grid).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText("1 page relue sur 3")).toBeTruthy();
  });

  it("edits the metadata of the page picked and hands them over", () => {
    const { onSavePage } = open(importIn("awaiting_review"));
    fireEvent.click(screen.getByRole("button", { name: /Page 2/ }));
    fireEvent.change(screen.getByLabelText("Titre de la page"), { target: { value: " Lettre " } });
    fireEvent.change(screen.getByLabelText("Sensibilité"), {
      target: { value: "personal_data" },
    });
    fireEvent.click(screen.getByLabelText("J’ai relu cette page"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la page" }));
    expect(onSavePage).toHaveBeenCalledWith(2, {
      title: "Lettre",
      date: { precision: "undated", start: null, end: null },
      sensitivity: "personal_data",
      reviewed: true,
    });
    expect(screen.getByRole("status").textContent).toContain("Page enregistrée");
  });

  it("does not save an incomplete date", () => {
    const { onSavePage } = open(importIn("awaiting_review"));
    fireEvent.change(screen.getByLabelText("Précision de la date"), { target: { value: "year" } });
    fireEvent.submit(screen.getByRole("form", { name: "Page 1" }));
    expect(onSavePage).not.toHaveBeenCalled();
  });

  it("confirms before accepting", () => {
    const { onAccept } = open(importIn("awaiting_review"));
    fireEvent.click(screen.getByRole("button", { name: "Accepter l’import…" }));
    expect(onAccept).not.toHaveBeenCalled();
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("irréversible");
    fireEvent.click(within(dialog).getByRole("button", { name: "Accepter et archiver" }));
    expect(onAccept).toHaveBeenCalledOnce();
  });

  it("confirms before rejecting", () => {
    const { onReject } = open(importIn("awaiting_review"));
    fireEvent.click(screen.getByRole("button", { name: "Rejeter l’import…" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Rejeter l’import" }),
    );
    expect(onReject).toHaveBeenCalledOnce();
  });

  it("offers neither accepting nor rejecting offline", () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const { onAccept, onReject } = open(importIn("awaiting_review"));
    const accept = screen.getByRole("button", { name: "Accepter l’import…" });
    const reject = screen.getByRole("button", { name: "Rejeter l’import…" });
    for (const button of [accept, reject]) {
      expect(button.getAttribute("aria-disabled")).toBe("true");
      fireEvent.click(button);
    }
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(onAccept).not.toHaveBeenCalled();
    expect(onReject).not.toHaveBeenCalled();
    expect(screen.getByText(/hors connexion/)).toBeTruthy();
  });

  it("says when there is nothing to review and cannot accept", () => {
    open(importIn("awaiting_review", { pages: [] }));
    expect(screen.getByText("Aucune page à relire.")).toBeTruthy();
    const accept = screen.getByRole("button", { name: "Accepter l’import…" });
    expect(accept.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(accept);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("is accessible", async () => {
    open(importIn("awaiting_review"));
    await expectAccessible();
  });
});
