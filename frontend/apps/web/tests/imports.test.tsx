// E7.4: the import screens against a faked API (E7.3 contracts).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { resources } from "@kimoko/i18n";
import { DOC } from "./documentsFixtures";
import { KNOWN_REQUEST_ERRORS } from "../src/features/imports/imports";
import { IMPORT_ERROR_CODES, importErrorKey } from "../src/features/imports/importErrors";
import { FILE, IMPORT, importPage, importRecord, importsApi, problem } from "./importsFixtures";
import {
  expectAccessible,
  fakeClient,
  hold,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "./support";

resetBetweenTests();

// The upload itself (parts, hash, scan) has its own tests: here it is told to succeed.
const upload = vi.hoisted(() => ({ run: vi.fn() }));
vi.mock("../src/features/documents/upload", async (original) => ({
  ...(await original<typeof import("../src/features/documents/upload")>()),
  fileUpload: vi.fn(() => upload),
}));

const PAGES = [importPage(1), importPage(2), importPage(3)];

function openImport(answer: (request: Request, path: string) => Response | null) {
  const fetch = serve(importsApi(answer));
  window.history.replaceState(null, "", `/imports/${IMPORT}`);
  renderApp(fakeClient(signedIn()), `/imports/${IMPORT}`);
  return fetch;
}

/** An import awaiting review, `extra` answering the writes. */
function openReview(extra: (request: Request, path: string) => Response | null = () => null) {
  return openImport((request, path) => {
    if (path === `/api/v1/imports/${IMPORT}`) return json(importRecord("awaiting_review"));
    if (path === `/api/v1/imports/${IMPORT}/pages`) return json({ items: PAGES });
    return extra(request, path);
  });
}

const sent = (fetch: ReturnType<typeof serve>, method: string, suffix: string) =>
  fetch.mock.calls
    .map(([request]) => request)
    .filter((r) => r.method === method && new URL(r.url).pathname.endsWith(suffix));

describe("states", () => {
  it("shows an indeterminate progress while converting, then the pages once converted", async () => {
    let reads = 0;
    openImport((_, path) => {
      if (path === `/api/v1/imports/${IMPORT}`) {
        reads += 1;
        return json(importRecord(reads < 2 ? "converting" : "awaiting_review"));
      }
      return path === `/api/v1/imports/${IMPORT}/pages` ? json({ items: PAGES }) : null;
    });
    expect(await screen.findByText(/plusieurs minutes/)).toBeTruthy();
    expect(screen.getByRole("progressbar").hasAttribute("value")).toBe(false);
    // Polled about every 2 s while the server works.
    expect(await screen.findByRole("list", { name: "Pages à relire" })).toBeTruthy();
    expect(reads).toBeGreaterThanOrEqual(2);
  }, 15_000);

  it("counts the pages archived while accepting, and offers the document once accepted", async () => {
    openImport((_, path) =>
      path === `/api/v1/imports/${IMPORT}`
        ? json(importRecord("accepting", { archived_pages: 1, page_count: 3 }))
        : null,
    );
    expect(await screen.findByText(/1 sur 3/)).toBeTruthy();
  });

  it("links to the document once accepted", async () => {
    openImport((_, path) =>
      path === `/api/v1/imports/${IMPORT}`
        ? json(importRecord("accepted", { archived_pages: 3 }))
        : null,
    );
    const link = await screen.findByRole("link", { name: "Voir le document" });
    expect(link.getAttribute("href")).toBe(`/documents/${DOC}`);
  });

  it("tells a failed import by its code, and that a new one is to be created", async () => {
    openImport((_, path) =>
      path === `/api/v1/imports/${IMPORT}`
        ? json(importRecord("failed", { error_code: "macros_present" }))
        : null,
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("macros");
    expect(alert.textContent).toContain("nouvel import");
  });

  it("falls back to a generic message for an unknown code, never showing it", async () => {
    openImport((_, path) =>
      path === `/api/v1/imports/${IMPORT}`
        ? json(importRecord("failed", { error_code: "virus_found:/secret/report.docx" }))
        : null,
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("n’a pas pu être importé");
    expect(alert.textContent).not.toContain("secret");
  });

  it("answers 404 like an import that does not exist, whoever owns it (INV-5)", async () => {
    openImport((_, path) =>
      path === `/api/v1/imports/${IMPORT}` ? problem(404, "NOT_FOUND") : null,
    );
    expect((await screen.findByRole("alert")).textContent).toContain("introuvable");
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

  it("has a message for every refusal of the requests", () => {
    for (const language of ["fr", "en"] as const) {
      const errors = resources[language].translation.imports.requestErrors as Record<
        string,
        string
      >;
      for (const code of KNOWN_REQUEST_ERRORS) {
        expect(errors[code]).toBeTruthy();
      }
    }
  });
});

describe("review", () => {
  it("lists the pages with their thumbnails and counts those reviewed", async () => {
    const fetch = openImport((_, path) => {
      if (path === `/api/v1/imports/${IMPORT}`) return json(importRecord("awaiting_review"));
      if (path === `/api/v1/imports/${IMPORT}/pages`) {
        return json({ items: [importPage(1, { reviewed: true }), importPage(2), importPage(3)] });
      }
      return null;
    });
    const grid = await screen.findByRole("list", { name: "Pages à relire" });
    expect(within(grid).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText("1 page relue sur 3")).toBeTruthy();
    // One link of 60 s per thumbnail, asked when it is shown.
    await waitFor(() => expect(sent(fetch, "GET", "/download-url")).toHaveLength(3));
    expect(grid.querySelector("img")?.getAttribute("src")).toBe("/api/v1/files/content/miniature");
  });

  it("shows the title given by the server as a default value", async () => {
    openReview();
    expect(await screen.findByText(/Titre proposé par Kimoko/)).toBeTruthy();
  });

  it("saves the changes with the etag, then marks the page reviewed", async () => {
    const fetch = openReview((request, path) => {
      if (request.method === "PATCH") return json(importPage(2, { title: "Lettre" }), 200);
      return path.endsWith(":review") ? json(importPage(2, { reviewed: true })) : null;
    });
    fireEvent.click(await screen.findByRole("button", { name: /Page 2/ }));
    fireEvent.change(screen.getByLabelText("Titre de la page"), { target: { value: " Lettre " } });
    fireEvent.change(screen.getByLabelText("Sensibilité"), { target: { value: "personal_data" } });
    fireEvent.click(screen.getByLabelText("J’ai relu cette page"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la page" }));
    await waitFor(() => expect(sent(fetch, "POST", ":review")).toHaveLength(1));
    const patch = sent(fetch, "PATCH", "/pages/2")[0];
    expect(patch?.headers.get("If-Match")).toBe('"p2-v1"');
    expect(await patch?.json()).toEqual({ title: "Lettre", sensitivity: "personal_data" });
  });

  it("does not offer « sacré » and does not save an incomplete date", async () => {
    const fetch = openReview();
    await screen.findByRole("button", { name: /Page 1/ });
    const options = within(screen.getByLabelText("Sensibilité")).getAllByRole("option");
    expect(options.map((option) => option.getAttribute("value"))).not.toContain("sacred");
    fireEvent.change(screen.getByLabelText("Précision de la date"), { target: { value: "year" } });
    fireEvent.submit(screen.getByRole("form", { name: "Page 1" }));
    expect(sent(fetch, "PATCH", "/pages/1")).toHaveLength(0);
  });

  it("starts again from the server when the page changed (412)", async () => {
    const fetch = openReview((request) =>
      request.method === "PATCH" ? problem(412, "VERSION_CONFLICT") : null,
    );
    fireEvent.change(await screen.findByLabelText("Titre de la page"), { target: { value: "X" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la page" }));
    expect((await screen.findByRole("alert")).textContent).toContain("a changé");
    await waitFor(() => expect(sent(fetch, "GET", "/pages").length).toBeGreaterThanOrEqual(2));
  });

  it("confirms before accepting, then sends the key and the « Non sourcé » choice", async () => {
    let reads = 0;
    const fetch = openImport((request, path) => {
      if (path === `/api/v1/imports/${IMPORT}`) {
        reads += 1;
        return json(importRecord(reads === 1 ? "awaiting_review" : "accepting", { page_count: 3 }));
      }
      if (path === `/api/v1/imports/${IMPORT}/pages`) return json({ items: PAGES });
      return path.endsWith("/accept")
        ? json({ id: IMPORT, state: "accepting", pages_to_archive: 3 }, 202)
        : null;
    });
    fireEvent.click(await screen.findByLabelText(/archivées « Non sourcé »/));
    fireEvent.click(screen.getByRole("button", { name: "Accepter l’import…" }));
    expect(sent(fetch, "POST", "/accept")).toHaveLength(0);
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("irréversible");
    fireEvent.click(within(dialog).getByRole("button", { name: "Accepter et archiver" }));
    // The state is read again: the pages are archived afterwards.
    expect(await screen.findByText(/0 sur 3/)).toBeTruthy();
    const post = sent(fetch, "POST", "/accept")[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toEqual({ unsourced_accepted: true });
  });

  it("names the pages that are not reviewed when the acceptance is refused", async () => {
    openReview((_, path) =>
      path.endsWith("/accept")
        ? problem(422, "IMPORT_PAGES_NOT_REVIEWED", { pages: [2, 3] })
        : null,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Accepter l’import…" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Accepter et archiver" }),
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Pages concernées : 2, 3");
  });

  it("confirms before rejecting, then sends a key", async () => {
    const fetch = openReview((_, path) =>
      path.endsWith("/reject") ? json(importRecord("rejected")) : null,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Rejeter l’import…" }));
    expect(sent(fetch, "POST", "/reject")).toHaveLength(0);
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Rejeter l’import" }),
    );
    await waitFor(() => expect(sent(fetch, "POST", "/reject")).toHaveLength(1));
    expect(sent(fetch, "POST", "/reject")[0]?.headers.get("Idempotency-Key")).toBeTruthy();
  });

  it("does not send twice while the answer is awaited", async () => {
    const fetch = openReview((_, path) => (path.endsWith("/accept") ? json({}, 202) : null));
    hold(fetch, "POST");
    fireEvent.click(await screen.findByRole("button", { name: "Accepter l’import…" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Accepter et archiver" }),
    );
    await waitFor(() => expect(sent(fetch, "POST", "/accept")).toHaveLength(1));
    const accept = screen.getByRole("button", { name: "Accepter l’import…" });
    expect(accept.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(accept);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("offers neither accepting nor rejecting offline", async () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const fetch = openReview();
    const accept = await screen.findByRole("button", { name: "Accepter l’import…" });
    const reject = screen.getByRole("button", { name: "Rejeter l’import…" });
    for (const button of [accept, reject]) {
      expect(button.getAttribute("aria-disabled")).toBe("true");
      fireEvent.click(button);
    }
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sent(fetch, "POST", "/accept")).toHaveLength(0);
    expect(within(screen.getByRole("main")).getByText(/hors connexion/)).toBeTruthy();
  });

  it("is accessible", async () => {
    openReview();
    await screen.findByRole("list", { name: "Pages à relire" });
    await expectAccessible();
  });
});

describe("start", () => {
  function openStart(search: string, answer: (request: Request, path: string) => Response | null) {
    upload.run.mockResolvedValue({ fileId: FILE });
    const fetch = serve(importsApi(answer));
    window.history.replaceState(null, "", `/imports/new${search}`);
    renderApp(fakeClient(signedIn()), `/imports/new${search}`);
    return fetch;
  }
  const choose = async () => {
    const input = await screen.findByLabelText("Fichier à importer");
    fireEvent.change(input, {
      target: { files: [new File(["x"], "fonds.docx", { type: "" })] },
    });
  };

  it("creates a new document and follows the import", async () => {
    const fetch = openStart("", (request, path) =>
      request.method === "POST" && path === "/api/v1/imports"
        ? json(importRecord("converting"), 202)
        : path === `/api/v1/imports/${IMPORT}`
          ? json(importRecord("converting"))
          : null,
    );
    fireEvent.change(await screen.findByLabelText("Titre du nouveau document"), {
      target: { value: " Fonds Mouyondzi " },
    });
    await choose();
    fireEvent.click(screen.getByRole("button", { name: "Envoyer et convertir" }));
    expect(await screen.findByText(/Conversion en cours/)).toBeTruthy();
    const post = sent(fetch, "POST", "/imports")[0];
    expect(post?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await post?.json()).toEqual({
      file_id: FILE,
      document: { title: "Fonds Mouyondzi", description: null },
    });
  });

  it("adds to the end of an existing document", async () => {
    const fetch = openStart(`?document=${DOC}`, (request, path) =>
      request.method === "POST" && path === "/api/v1/imports"
        ? json(importRecord("converting"), 202)
        : null,
    );
    expect(screen.queryByLabelText("Titre du nouveau document")).toBeNull();
    await choose();
    fireEvent.click(await screen.findByRole("button", { name: "Envoyer et convertir" }));
    await waitFor(() => expect(sent(fetch, "POST", "/imports")).toHaveLength(1));
    expect(await sent(fetch, "POST", "/imports")[0]?.json()).toEqual({
      file_id: FILE,
      document_id: DOC,
    });
  });

  it.each([
    ["IMPORT_IN_PROGRESS", 409, "Un import est déjà en cours pour ce document"],
    ["DOCUMENT_SEALED", 409, "scellé"],
    ["FILE_NOT_CLEAN", 422, "pas encore passé la vérification"],
    ["FORBIDDEN_ACTION", 403, "pas le droit"],
  ])("tells %s", async (code, status, text) => {
    openStart(`?document=${DOC}`, (request, path) =>
      request.method === "POST" && path === "/api/v1/imports" ? problem(status, code) : null,
    );
    await choose();
    fireEvent.click(await screen.findByRole("button", { name: "Envoyer et convertir" }));
    expect((await screen.findByRole("alert")).textContent).toContain(text);
  });

  it("does not upload the file again when only the creation failed", async () => {
    let answers = 0;
    openStart(`?document=${DOC}`, (request, path) => {
      if (request.method !== "POST" || path !== "/api/v1/imports") return null;
      answers += 1;
      return answers === 1 ? problem(500, "INTERNAL_ERROR") : json(importRecord("converting"), 202);
    });
    await choose();
    fireEvent.click(await screen.findByRole("button", { name: "Envoyer et convertir" }));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Envoyer et convertir" }));
    await waitFor(() => expect(answers).toBe(2));
    expect(upload.run).toHaveBeenCalledTimes(1);
  });

  it("is not offered offline", async () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const fetch = openStart(`?document=${DOC}`, () => null);
    await choose();
    const submit = await screen.findByRole("button", { name: "Envoyer et convertir" });
    expect(submit.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(submit);
    expect(upload.run).not.toHaveBeenCalled();
    expect(sent(fetch, "POST", "/imports")).toHaveLength(0);
    expect(within(screen.getByRole("main")).getByText(/hors connexion/)).toBeTruthy();
  });
});
