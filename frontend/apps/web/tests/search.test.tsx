// E9.3: the "Recherche" screen and the opening of a page at the passage found.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC, documentsApi, page as pageOf } from "./documentsFixtures";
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

const PAGE = "0193a000-0000-7000-8000-0000000000a1";
const BLOCK = "0193a000-0000-7000-8000-0000000000b1";
const hit = (over: object = {}) => ({
  page_id: PAGE,
  document: { id: DOC, title: "Mouyondzi" },
  page_number: 12,
  page_state: "archived",
  page_title: "Le marché",
  snippet: "… <mark>marchés</mark> se tenaient &lt;b&gt;chaque&lt;/b&gt; samedi",
  highlights: [{ block_id: BLOCK, word_start: 1, word_end: 2 }],
  score: 0.8,
  citation: { text: "Mouyondzi, page 12, archivée le 11/12/2026", public_identifier: null },
  ...over,
});

type Answer = (query: URLSearchParams) => Response;
function searchApi(answer: Answer) {
  return documentsApi((request) => {
    const url = new URL(request.url);
    return url.pathname === "/api/v1/search" ? answer(url.searchParams) : null;
  });
}
const page = (items: object[], next_cursor: string | null = null, total_estimate = items.length) =>
  json({ items, next_cursor, total_estimate });

async function openSearch(answer: Answer) {
  const fetch = serve(searchApi(answer));
  renderApp(fakeClient(signedIn()));
  fireEvent.click(await screen.findByRole("link", { name: "Recherche" }));
  return fetch;
}
async function ask(text: string) {
  fireEvent.change(await screen.findByRole("searchbox", { name: "Mot ou expression" }), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: "Rechercher" }));
}

describe("search screen (E9.3)", () => {
  it("asks nothing before a word is given", async () => {
    const fetch = await openSearch(() => page([]));
    expect(await screen.findByText(/Saisissez un mot/)).toBeTruthy();
    expect(fetch.mock.calls.some(([r]) => new URL(r.url).pathname === "/api/v1/search")).toBe(
      false,
    );
    await expectAccessible();
  });

  it("shows the hits with a marked snippet, a citation, an estimate and no injected HTML", async () => {
    await openSearch(() => page([hit()], null, 37));
    await ask("marché");
    const link = await screen.findByRole("link", { name: /Mouyondzi · Page 12 · Le marché/ });
    expect(link.getAttribute("href")).toContain(`/pages/${PAGE}`);
    expect(decodeURIComponent(link.getAttribute("href") ?? "")).toContain(`hl=${BLOCK}:1-2`);
    expect(screen.getByText("Environ 37 résultats")).toBeTruthy();
    const item = link.closest("li") as HTMLElement;
    expect(item.querySelector("mark")?.textContent).toBe("marchés");
    // The escaped tag is shown as text; no element was created from it.
    expect(item.textContent).toContain("<b>chaque</b>");
    expect(item.querySelector("b")).toBeNull();
    expect(within(item).getByText("Mouyondzi, page 12, archivée le 11/12/2026")).toBeTruthy();
    await expectAccessible();
  });

  it("gives a draft neither citation nor page number", async () => {
    await openSearch(() => page([hit({ page_state: "draft", page_number: null, citation: null })]));
    await ask("marché");
    const link = await screen.findByRole("link", { name: /Mouyondzi · Brouillon/ });
    expect((link.closest("li") as HTMLElement).textContent).not.toContain("archivée le");
  });

  it("sends the filters, and loads the next page with its cursor only", async () => {
    const seen: URLSearchParams[] = [];
    await openSearch((query) => {
      seen.push(query);
      return query.get("cursor") === null
        ? page([hit()], "c1", 2)
        : page([hit({ page_id: "0193a000-0000-7000-8000-0000000000a2", page_title: "Suite" })]);
    });
    fireEvent.change(await screen.findByLabelText("Pages"), { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText("Type de bloc"), { target: { value: "text" } });
    await ask("marché");
    await screen.findByRole("link", { name: /Le marché/ });
    expect(seen[0]?.get("state")).toBe("all");
    expect(seen[0]?.get("type")).toBe("text");
    expect(seen[0]?.get("cursor")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Charger la suite" }));
    await screen.findByRole("link", { name: /Suite/ });
    expect(seen[1]?.get("cursor")).toBe("c1");
    expect(seen[1]?.get("q")).toBe("marché");
    // A new search starts again without the cursor.
    await ask("port");
    await waitFor(() => expect(seen[seen.length - 1]?.get("q")).toBe("port"));
    expect(seen[seen.length - 1]?.get("cursor")).toBeNull();
  });

  it("says plainly that nothing was found", async () => {
    await openSearch(() => page([]));
    await ask("zzz");
    expect(await screen.findByText(/Aucune page ne correspond/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("names the invalid field (422)", async () => {
    await openSearch(() =>
      json(
        { status: 422, code: "VALIDATION_ERROR", errors: [{ field: "from", code: "RANGE" }] },
        422,
      ),
    );
    await ask("marché");
    expect(await screen.findByText(/date de début est invalide/)).toBeTruthy();
  });

  it("offers to start again when the cursor is refused (400)", async () => {
    let first = true;
    await openSearch((query) => {
      if (query.get("cursor") !== null) return json({ status: 400, code: "INVALID_CURSOR" }, 400);
      const body = first ? page([hit()], "c1") : page([hit()]);
      first = false;
      return body;
    });
    await ask("marché");
    fireEvent.click(await screen.findByRole("button", { name: "Charger la suite" }));
    expect(await screen.findByText(/n'est plus valable/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Relancer la recherche" }));
    await waitFor(() => expect(screen.queryByText(/n'est plus valable/)).toBeNull());
    expect(await screen.findByRole("link", { name: /Le marché/ })).toBeTruthy();
  });

  it("leaves the second factor to the banner (403 MFA_REQUIRED)", async () => {
    await openSearch(() => json({ status: 403, code: "MFA_REQUIRED" }, 403));
    await ask("marché");
    await waitFor(() => expect(screen.queryByText("Recherche en cours…")).toBeNull());
    expect(screen.queryByText("La recherche n'a pas pu aboutir.")).toBeNull();
  });
});

describe("opening a page at the passage found (E9.3)", () => {
  const archived = {
    ...pageOf("a1", "Le marché"),
    state: "archived",
    number: 12,
    can: {},
    blocks: [],
    consents: [],
    seal: {
      sealed_hash: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      sealed_hash_short: "9f86d081",
      archived_at: "2026-12-11T14:18:00Z",
      archived_by: { id: "u1", display_name: "Auteur fictif", orcid: null },
      manifest_version: 1,
    },
    citation: { text: "Mouyondzi, page 12, archivée le 11/12/2026", public_identifier: null },
  };
  const recognised = (plain_text: string) => ({
    page_id: PAGE,
    blocks: [
      {
        block_id: BLOCK,
        position: 1,
        type: "image",
        text: {
          engine: "tesseract",
          engine_version: "5.3",
          quality_score: 0.9,
          plain_text,
          layout_file_id: null,
        },
        derivatives: [],
      },
    ],
  });

  async function open(plain_text: string, highlights: object[]) {
    serve(
      documentsApi((request) => {
        const path = new URL(request.url).pathname;
        if (path === "/api/v1/search") return page([hit({ highlights })]);
        if (path === `/api/v1/pages/${PAGE}`) return json(archived, 200, { ETag: '"a2"' });
        if (path === `/api/v1/pages/${PAGE}/text`) return json(recognised(plain_text));
        return null;
      }),
    );
    renderApp(fakeClient(signedIn()));
    fireEvent.click(await screen.findByRole("link", { name: "Recherche" }));
    await ask("marché");
    fireEvent.click(await screen.findByRole("link", { name: /Le marché/ }));
  }

  it("marks the words found and puts the first one in focus", async () => {
    await open("Les marchés se tenaient chaque samedi", [
      { block_id: BLOCK, word_start: 1, word_end: 2 },
    ]);
    const mark = await waitFor(() => {
      const found = document.querySelector(".recognized-text mark");
      if (found === null) throw new Error("no mark yet");
      return found as HTMLElement;
    });
    expect(mark.textContent).toBe("marchés");
    await waitFor(() => expect(document.activeElement).toBe(mark));
    await expectAccessible();
  });

  it("opens the slices far enough to show a passage far into a long text", async () => {
    const words = Array.from({ length: 3000 }, () => "mot");
    words[2500] = "marché";
    await open(words.join(" "), [{ block_id: BLOCK, word_start: 2500, word_end: 2501 }]);
    const mark = await waitFor(() => {
      const found = document.querySelector(".recognized-text mark");
      if (found === null) throw new Error("no mark yet");
      return found as HTMLElement;
    });
    expect(mark.textContent).toBe("marché");
    expect(document.querySelectorAll(".recognized-text").length).toBeGreaterThan(1);
  });
});
