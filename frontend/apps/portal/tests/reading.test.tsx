// @vitest-environment jsdom
// The publication and the page (P8): what a visitor reads, and what must never show.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PageScreen, { generateMetadata as pageMetadata } from "../app/p/[org]/[slug]/[number]/page";
import PublicationScreen, {
  generateMetadata as publicationMetadata,
} from "../app/p/[org]/[slug]/page";
import type { PublicPage } from "../lib/api";
import { type Answer, block, detail, list, pageSummary, publicPage, stubApi } from "./fixtures";
import { dom, expectAccessible, href, text } from "./support";

vi.mock("next/headers", () => ({ headers: () => Promise.resolve(new Headers()) }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));

const PUBLICATION = "/public/v1/publications/lokanda/paroles";
const PAGES = `${PUBLICATION}/pages`;
const undated = { start: null, end: null, precision: "undated" };

const publicationProps = (query = {}) => ({
  params: Promise.resolve({ org: "lokanda", slug: "paroles" }),
  searchParams: Promise.resolve(query),
});
const pageProps = (number = "12", query = {}) => ({
  params: Promise.resolve({ org: "lokanda", slug: "paroles", number }),
  searchParams: Promise.resolve(query),
});
const readPublication = async (query = {}) => dom(await PublicationScreen(publicationProps(query)));
async function readPage(over: Partial<PublicPage> = {}) {
  stubApi({ [`${PAGES}/12`]: { body: publicPage(over) } });
  return dom(await PageScreen(pageProps()));
}

beforeEach(() => vi.stubEnv("KIMOKO_PUBLIC_API_URL", "http://public-api:8000"));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("publication", () => {
  it("shows its terms and its pages by number", async () => {
    stubApi({
      [PUBLICATION]: { body: detail() },
      [PAGES]: list([
        pageSummary(),
        pageSummary({ number: 14, title: null, date: undated, is_partial: true, thumbnail: null }),
        pageSummary({ number: 16, title: "canari-retrait", withdrawn: true }),
      ]),
    });
    const page = await readPublication();
    expect(text(page, "h1")).toEqual(["Paroles de piroguiers"]);
    expect(text(page, ".terms li")).toEqual([
      "1974",
      "Entretiens",
      "histoire",
      "11 décembre 2026",
      "17 pages publiées",
      "jusqu’au 31 décembre 2030",
      "CC BY-SA 4.0 : réutilisation en citant l'auteur, sous la même licence",
      "Téléchargement autorisé",
    ]);
    expect(text(page, ".folio b")).toEqual(["12", "14", "16"]);
    expect(text(page, ".entry h3")).toEqual(["Le jour de la crue", "Page 14", "Page retirée"]);
    expect(text(page, ".flag")).toEqual(["Extrait"]);
    // The address that the API and OAI-PMH write.
    expect(href(page, "Le jour de la crue")).toBe("/p/lokanda/paroles/12");
    expect(page.querySelectorAll("img.thumbnail")).toHaveLength(1);
    expect(page.body.innerHTML).not.toContain("canari");
    await expectAccessible(page);
  });

  it("leads from its type and its category to the publications that share them", async () => {
    const long = "t".repeat(101); // the API refuses to filter on it
    stubApi({
      [PUBLICATION]: { body: detail({ doc_type: "Récits & chants" }) },
      [PAGES]: list([]),
    });
    const page = await readPublication();
    expect(href(page, "Récits & chants")).toBe("/recherche?type=R%C3%A9cits+%26+chants");
    expect(href(page, "histoire")).toBe("/recherche?category=histoire");
    stubApi({ [PUBLICATION]: { body: detail({ doc_type: long }) }, [PAGES]: list([]) });
    const other = await readPublication();
    expect(text(other, ".terms li")).toContain(long);
    expect(href(other, long)).toBeUndefined();
  });

  it("reads by chronology, with the years in the margin", async () => {
    const requests = stubApi({
      [PUBLICATION]: { body: detail() },
      [PAGES]: list([pageSummary(), pageSummary({ number: 14, date: undated })], "n2"),
    });
    const page = await readPublication({ order: "chronology" });
    const asked = new URL(requests.find((r) => r.url.includes("/pages?"))?.url ?? "");
    expect(asked.searchParams.get("order")).toBe("chronology");
    expect(text(page, ".folio")).toEqual(["1958", "Sans date"]);
    expect(text(page, "[aria-current]")).toEqual(["Chronologie"]);
    expect(href(page, "Pages suivantes")).toBe("/p/lokanda/paroles?order=chronology&cursor=n2");
  });

  it("says what is not stated, and shows an unknown licence as it is", async () => {
    const bare = { description: null, license: null, download_allowed: false, expires_at: null };
    stubApi({ [PUBLICATION]: { body: detail(bare) }, [PAGES]: list([pageSummary()]) });
    expect(text(await readPublication(), ".terms li").slice(-2)).toEqual([
      "Aucune licence indiquée",
      "Consultation seule",
    ]);
    stubApi({ [PUBLICATION]: { body: detail({ license: "Etalab-2.0" }) }, [PAGES]: list([]) });
    expect(text(await readPublication(), ".terms li")).toContain("Etalab-2.0");
  });

  it.each<[string, Answer, Answer, string]>([
    ["an outage", { status: 503 }, list([]), "Le portail ne répond pas"],
    ["the rate limit", { body: detail() }, { status: 429 }, "Trop de demandes"],
    [
      "a stale cursor",
      { body: detail() },
      { status: 400 },
      "Cette suite de liste n’est plus valable",
    ],
  ])("explains %s, in the page and in the tab", async (_name, publication, pages, title) => {
    stubApi({ [PUBLICATION]: publication, [PAGES]: pages });
    expect(text(await readPublication({ cursor: "c" }), "h1")).toEqual([title]);
    expect(await publicationMetadata(publicationProps())).toEqual({ title });
  });

  it("says that a list is empty and leads back to its first page", async () => {
    stubApi({ [PUBLICATION]: { body: detail() }, [PAGES]: list([]) });
    const page = await readPublication({ order: "chronology", cursor: "c" });
    expect(text(page, ".empty")).toEqual(["Aucune page à afficher."]);
    expect(href(page, "Revenir à la première page de la liste")).toBe(
      "/p/lokanda/paroles?order=chronology",
    );
  });

  it("is an outage, not an unknown address, when only its list is missing", async () => {
    stubApi({ [PUBLICATION]: { body: detail() }, [PAGES]: { status: 404 } });
    expect(text(await readPublication(), "h1")).toEqual(["Le portail ne répond pas"]);
  });

  it("is not found once withdrawn, suspended or expired", async () => {
    stubApi({ [PUBLICATION]: { status: 404 }, [PAGES]: { status: 404 } });
    await expect(readPublication()).rejects.toThrow("NEXT_NOT_FOUND");
  });
});

describe("page", () => {
  it("shows its content with its trust and its citation", async () => {
    const page = await readPage();
    expect(text(page, "h1")).toEqual(["Le jour de la crue"]);
    expect(text(page, ".sheet > .folio b")).toEqual(["12"]);
    expect(text(page, ".leaf > .facts")[0]).toContain("Archivée le 23 novembre 2026");
    expect(text(page, ".prose")).toEqual(["Ce matin l’eau a pris les étals."]);
    const [trust] = text(page, ".trust");
    for (const word of ["Fait documenté", "Humaine", "Validé"]) expect(trust).toContain(word);
    expect(trust).toContain("Validé par Archiviste fictive le 2 décembre 2026");
    // The API gives no detail of the sources yet: said, never presented as unsourced.
    expect(trust).toContain("Source enregistrée, détail non disponible");
    expect(trust).not.toContain("Non sourcé");
    // The same stable citation as in the private space (H-18), as the API recorded it.
    const reference = page.querySelector(".reference");
    expect(reference?.textContent).toContain(
      "Paroles de piroguiers, page 12, archivée le 23/11/2026",
    );
    expect(text(reference, "code")).toContain("lokanda/paroles/p/12");
    expect(href(page, "RIS")).toBe("/public/v1/cite/lokanda/paroles/12?format=ris");
    expect(href(page, "Télécharger en PDF")).toBe(`${PAGES}/12/files/public_copy`);
    expect(page.querySelector('[rel="prev"]')?.getAttribute("href")).toBe("/p/lokanda/paroles/11");
    expect(page.querySelector('[rel="next"]')?.getAttribute("href")).toBe("/p/lokanda/paroles/14");
    await expectAccessible(page);
  });

  it("marks a block without a source, and tells the sources it knows (INV-8)", async () => {
    const page = await readPage({
      blocks: [
        block({ unsourced: true }),
        block({
          position: 2,
          sources: [{ type_label: "Source orale", reference: "Entretien fictif" }],
          attribution_labels: [{ code: "TK-A", label: "Attribution TK" }],
        }),
      ],
    });
    const [first, second] = text(page, ".trust");
    expect(first).toContain("Non sourcé");
    expect(first).not.toContain("Source enregistrée");
    expect(second).toContain("Source orale : Entretien fictif");
    expect(second).toContain("Attribution TK");
    expect(second).not.toContain("Non sourcé");
  });

  it("keeps a contested content visible", async () => {
    const trust = { ...block().trust, validation_level: "contested", validated_by: null };
    const page = await readPage({ blocks: [block({ trust })] });
    expect(text(page, ".trust")[0]).toContain("Contesté");
    expect(text(page, ".prose")).toHaveLength(1);
  });

  it("shows an image and opens a PDF from the public API", async () => {
    const media = (position: number) => `${PAGES}/12/blocks/${position}/media`;
    const page = await readPage({
      blocks: [
        block({
          type: "image",
          html: null,
          media: { light: media(1), thumbnail: null },
          caption: "Relevé",
        }),
        block({
          position: 2,
          type: "image",
          html: null,
          media: { light: media(2), thumbnail: null },
        }),
        block({
          position: 3,
          type: "pdf",
          html: null,
          media: { light: media(3), thumbnail: null },
        }),
      ],
    });
    const images = [...page.querySelectorAll(".block img")];
    expect(images.map((image) => image.getAttribute("src"))).toEqual([media(1), media(2)]);
    expect(images.map((image) => image.getAttribute("alt"))).toEqual([
      "Image du document",
      "Image du document, sans description",
    ]);
    expect(images.map((image) => image.getAttribute("loading"))).toEqual(["eager", "lazy"]);
    expect(text(page, "figcaption")).toEqual(["Relevé"]);
    expect(href(page, "Ouvrir le PDF")).toBe(media(3));
    await expectAccessible(page);
  });

  it("keeps a single main title when a block has headings of its own", async () => {
    const html = "<h1>Marché</h1><h6>Prix</h6><p>&lt;h1&gt;</p>";
    const page = await readPage({ blocks: [block({ html })] });
    expect(text(page, "h1")).toEqual(["Le jour de la crue"]);
    expect(page.querySelector(".prose")?.innerHTML).toBe(
      "<h2>Marché</h2><h6>Prix</h6><p>&lt;h1&gt;</p>",
    );
  });

  it.each([
    ["<h2>Marché</h2><h3>Prix</h3>", "<h2>Marché</h2><h3>Prix</h3>"],
    ["<h4>Marché</h4><h5>Prix</h5>", "<h2>Marché</h2><h3>Prix</h3>"],
  ])("skips no level below the title: %s", async (html, shown) => {
    const page = await readPage({ blocks: [block({ html })] });
    expect(page.querySelector(".prose")?.innerHTML).toBe(shown);
  });

  it("names a page without a title or a date", async () => {
    const page = await readPage({ title: null, date: undated });
    expect(text(page, "h1")).toEqual(["Page 12"]);
    expect(text(page, ".leaf > .facts > span")[0]).toBe("Sans date");
  });

  it("tells what is known of a source, once", async () => {
    const book = { type_label: "Livre", reference: "Mbemba, 1974" };
    const sources = [book, book, { type_label: "Carte" }, { note: "canari" }];
    const page = await readPage({ blocks: [block({ sources })] });
    const lines = text(page, ".trust > p");
    expect(lines.filter((line) => line?.includes("Mbemba, 1974"))).toHaveLength(1);
    expect(lines).toContain("Carte");
    expect(page.body.innerHTML).not.toContain("canari");
  });

  it.each([
    ["copies the citation with its link", true, "Citation copiée."],
    ["says when it cannot be copied", false, "Copie impossible : sélectionnez la citation."],
  ])("%s", async (_name, allowed, said) => {
    const writeText = vi.fn(() => (allowed ? Promise.resolve() : Promise.reject(new Error())));
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    stubApi({ [`${PAGES}/12`]: { body: publicPage() } });
    document.body.replaceChildren();
    const screen = await PageScreen(pageProps());
    const root = createRoot(document.body.appendChild(document.createElement("div")));
    await act(async () => root.render(screen));
    const button = [...document.querySelectorAll("button")].find(
      (found) => found.textContent === "Copier la citation",
    );
    await act(async () => button?.click());
    expect(writeText).toHaveBeenCalledWith(
      "Paroles de piroguiers, page 12, archivée le 23/11/2026. " +
        "https://portail.example/p/lokanda/paroles/12",
    );
    expect(text(document, "[role=status]")).toEqual([said]);
    act(() => root.unmount());
  });

  it("links an erratum and the page it corrects, and says that it is an excerpt", async () => {
    const link = (number: number) => ({ number, permalink: "https://canari.example" });
    const page = await readPage({ erratum: link(57), corrects: link(3), is_partial: true });
    expect(text(page, ".alert").join(" ")).toContain("Cette page a été corrigée.");
    expect(href(page, "Lire l’erratum, page 57")).toBe("/p/lokanda/paroles/57");
    expect(href(page, "Lire la page 3")).toBe("/p/lokanda/paroles/3");
    expect(text(page, ".alert").join(" ")).toContain("Extrait.");
    await expectAccessible(page);
  });

  it("offers neither the file nor its fingerprint when the download is not allowed", async () => {
    const page = await readPage({ download_allowed: false });
    expect(href(page, "Télécharger en PDF")).toBeUndefined();
    expect(page.body.innerHTML).not.toContain("9f2c");
    expect(page.body.textContent).toContain("Consultation seule");
  });

  it("keeps the number and the citation of a withdrawn page, and nothing else (H-02)", async () => {
    const page = await readPage({
      title: "canari-titre",
      blocks: [],
      withdrawn_notice: "Page retirée le 10/12/2026.",
      public_sha256: "canari",
    });
    expect(text(page, "h1")).toEqual(["Page retirée"]);
    expect(text(page, ".alert")).toEqual(["Page retirée le 10/12/2026."]);
    expect(text(page, ".sheet > .folio b")).toEqual(["12"]);
    expect(page.body.textContent).toContain("page 12, archivée le 23/11/2026");
    expect(page.body.innerHTML).not.toContain("canari");
    expect(href(page, "Télécharger en PDF")).toBeUndefined();
    await expectAccessible(page);
  });

  it("shows a withdrawn page that comes without a notice", async () => {
    const page = await readPage({ blocks: [] });
    expect(text(page, "h1")).toEqual(["Page retirée"]);
    expect(text(page, ".alert")).toEqual([]);
  });

  it("explains the rate limit", async () => {
    stubApi({ [`${PAGES}/12`]: { status: 429 } });
    expect(text(dom(await PageScreen(pageProps())), "h1")).toEqual(["Trop de demandes"]);
  });

  it.each(["0", "012", "12a", "-1", "1.0", "2147483648", "%31"])(
    "does not ask the API for the number %s",
    async (number) => {
      const requests = stubApi({});
      await expect(PageScreen(pageProps(number))).rejects.toThrow("NEXT_NOT_FOUND");
      expect(requests).toHaveLength(0);
    },
  );

  it("is not found when it is not published", async () => {
    stubApi({ [`${PAGES}/12`]: { status: 404, body: { detail: "canari" } } });
    await expect(PageScreen(pageProps())).rejects.toThrow("NEXT_NOT_FOUND");
    expect(await pageMetadata(pageProps())).toEqual({ title: "Page introuvable" });
  });

  it("explains an outage and retries the same page", async () => {
    stubApi({ [`${PAGES}/12`]: new TypeError("canari") });
    const page = dom(await PageScreen(pageProps()));
    expect(text(page, "h1")).toEqual(["Le portail ne répond pas"]);
    expect(href(page, "Réessayer")).toBe("/p/lokanda/paroles/12");
    expect(page.body.innerHTML).not.toContain("canari");
  });

  it("gives the tab its title and its permanent address", async () => {
    stubApi({ [`${PAGES}/12`]: { body: publicPage({ title: null }) } });
    expect(await pageMetadata(pageProps())).toEqual({
      title: "Page 12 – Paroles de piroguiers",
      alternates: { canonical: "https://portail.example/p/lokanda/paroles/12" },
    });
  });
});

describe("page opened from a search", () => {
  const POSITIONS = `${PAGES}/12/positions`;
  const media = (position: number) => ({
    light: `${PAGES}/12/blocks/${position}/media`,
    thumbnail: null,
  });
  const words = block({ html: "<p>Au <strong>marché</strong>, les Marchés.</p>" });
  const image = block({ position: 2, type: "image", html: null, media: media(2) });
  const pdf = block({ position: 3, type: "pdf", html: null, media: media(3) });
  const word = (t: string, b = [10, 20, 40, 30]) => ({ t, b, o: 0 });
  const read = (position: number, ...pages: ReturnType<typeof word>[][]) => ({
    position,
    offset: 0,
    unit: "pixel",
    pages: pages.map((found, index) => ({
      page: index + 1,
      width: 1000,
      height: 1400,
      words: found,
    })),
  });
  const located = (...blocks: unknown[]) => ({ body: { version: 1, blocks } });
  const query = { q: "marché", formes: "marches" };

  /** The page, and the paths asked to the API. */
  async function open(
    blocks: PublicPage["blocks"],
    positions?: Answer,
    asked: Record<string, string> = query,
    over: Partial<PublicPage> = {},
  ) {
    const requests = stubApi({
      [`${PAGES}/12`]: { body: publicPage({ blocks, ...over }) },
      ...(positions !== undefined && { [POSITIONS]: positions }),
    });
    const page = dom(await PageScreen(pageProps("12", asked)));
    return { page, paths: requests.map((request) => new URL(request.url).pathname) };
  }

  it("marks the words, frames them in the image and gives the pages of the PDF", async () => {
    const { page } = await open(
      [words, image, pdf],
      located(
        read(2, [word("l'étal"), word("marché,", [200, 110, 330, 120]), word("MARCHES")]),
        read(3, [word("canari")], [word("marché")], [], [], [word("marche"), word("marchés")]),
      ),
    );
    expect(text(page, ".prose mark")).toEqual(["marché", "Marchés"]);
    expect(text(page, ".prose")).toEqual(["Au marché, les Marchés."]);
    expect(text(page, ".found p")).toEqual(["Passages surlignés pour « marché » : 4"]);
    expect(href(page, "Aller au premier")).toBe("#passage");
    expect(page.querySelectorAll("#passage")).toHaveLength(1);
    expect(page.querySelector("#passage")?.closest("strong")).not.toBeNull();
    expect(href(page, "Retirer le surlignage")).toBe("/p/lokanda/paroles/12");
    const shown = page.querySelector(".framed img");
    expect([shown?.getAttribute("width"), shown?.getAttribute("height")]).toEqual(["1000", "1400"]);
    expect(page.querySelector(".framed svg")?.getAttribute("viewBox")).toBe("0 0 1000 1400");
    const frames = [...page.querySelectorAll("rect")].map((frame) =>
      ["x", "y", "width", "height"].map((name) => Number(frame.getAttribute(name))),
    );
    expect(frames).toEqual([
      [200, 110, 130, 10],
      [10, 20, 30, 10],
    ]);
    expect(text(page, ".file p")[0]).toContain("«\u00a0marché\u00a0» dans ce PDF");
    expect(href(page, "page 2")).toBe(`${media(3).light}#page=2`);
    expect(text(page, ".file p a")).toEqual(["page 2", "page 5"]);
    expect(href(page, "page 5")).toBe(`${media(3).light}#page=5`);
    // Canary: a word that was not searched for never leaves the server.
    expect(page.body.innerHTML).not.toContain("canari");
    await expectAccessible(page);
  });

  it("starts in the image when the text does not hold the words", async () => {
    const { page } = await open([block(), image], located(read(2, [word("marché")])));
    expect(page.querySelector("#passage")?.tagName.toLowerCase()).toBe("rect");
    expect(text(page, ".found p")[0]).toMatch(/: 1$/);
  });

  it("leads to the PDF when only a PDF holds the words", async () => {
    const { page } = await open([block(), pdf], located(read(3, [word("marché")])));
    expect(text(page, ".found p")).toEqual(["« marché » se trouve dans un PDF de cette page"]);
    expect(href(page, "Aller au premier")).toBe("#passage");
    expect(page.querySelector("#passage")?.closest(".file")).not.toBeNull();
    await expectAccessible(page);
  });

  it("says that nothing was found, and that the pages of a PDF are not known", async () => {
    const { page } = await open([block(), image, pdf], located(read(2, [word("canari")])));
    expect(text(page, ".found p")).toEqual(["Aucun passage surligné pour « marché »"]);
    expect(href(page, "Aller au premier")).toBeUndefined();
    expect(href(page, "Retirer le surlignage")).toBe("/p/lokanda/paroles/12");
    expect(text(page, ".file p")).toEqual([
      "Pages non indiquées pour « marché » : utilisez la recherche du lecteur PDF.",
    ]);
    expect(page.querySelector("#passage, svg rect, .framed")).toBeNull();
    expect(page.body.innerHTML).not.toContain("canari");
    await expectAccessible(page);
  });

  it.each<[string, Answer]>([
    ["absent", { status: 404, body: { detail: "canari" } }],
    ["unavailable", { status: 503, body: { detail: "canari" } }],
    ["unreachable", new TypeError("canari")],
    ["not JSON", { raw: "<canari" }],
    ["of another shape", { body: { version: 1, blocks: "canari" } }],
  ])("still shows the page and marks its text when the positions are %s", async (_name, answer) => {
    const { page, paths } = await open([words, image, pdf], answer);
    expect(paths).toContain(POSITIONS);
    expect(text(page, ".prose mark")).toHaveLength(2);
    expect(page.querySelectorAll(".block img")).toHaveLength(1);
    expect(text(page, ".file p")[0]).toMatch(/^Pages non indiquées/);
    expect(page.body.innerHTML).not.toContain("canari");
  });

  it("does not ask for the positions of a page of text", async () => {
    const { page, paths } = await open([words]);
    expect(paths).not.toContain(POSITIONS);
    expect(text(page, "mark")).toHaveLength(2);
  });

  it.each([{}, { q: "" }, { q: "le" }, { formes: "marches" }, { q: "x".repeat(201) }])(
    "leaves the page as it is without words to look for: %j",
    async (asked: Record<string, string>) => {
      const { page, paths } = await open([words, image, pdf], undefined, asked);
      expect(paths).not.toContain(POSITIONS);
      expect(page.querySelector("mark, .found, .framed, #passage, .file p")).toBeNull();
      expect(page.querySelector(".prose")?.innerHTML).toBe(words.html);
      expect(page.querySelector("figure")?.innerHTML).toBe(
        `<img src="${media(2).light}" alt="Image du document, sans description" loading="lazy">`,
      );
    },
  );

  it("highlights nothing in a withdrawn page (H-02)", async () => {
    const { page, paths } = await open([], undefined, query, { withdrawn_notice: "Page retirée." });
    expect(paths).not.toContain(POSITIONS);
    expect(page.querySelector(".found")).toBeNull();
  });

  it.each([`<script>alert(1)</script>`, `"><img src=x onerror=alert(1)>`])(
    "shows the words of the address as text: %s",
    async (q) => {
      const positions = located(read(3, [word("alert")]));
      const { page } = await open([words, pdf], positions, { q, formes: q });
      expect(page.querySelector("script, [onerror], .found img, .file img")).toBeNull();
      expect(text(page, ".found p")[0]).toContain(q);
      expect(text(page, ".file p")[0]).toContain(q);
    },
  );

  it("keeps the words when it retries, and out of the permanent address", async () => {
    stubApi({ [`${PAGES}/12`]: new TypeError("canari") });
    const page = dom(await PageScreen(pageProps("12", query)));
    expect(href(page, "Réessayer")).toBe("/p/lokanda/paroles/12?q=march%C3%A9&formes=marches");
    stubApi({ [`${PAGES}/12`]: { body: publicPage() } });
    const { alternates } = await pageMetadata(pageProps("12", query));
    expect(alternates).toEqual({ canonical: "https://portail.example/p/lokanda/paroles/12" });
  });
});
