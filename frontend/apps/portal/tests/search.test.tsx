// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import HomePage from "../app/page";
import SearchPage, { generateMetadata } from "../app/recherche/page";
import { NavLinks } from "../components/NavLinks";
import { snippetSegments } from "../lib/snippet";
import { type Answer, found, hit, list, publication, stubApi } from "./fixtures";
import { dom, expectAccessible, href, text } from "./support";

vi.mock("next/headers", () => ({ headers: () => Promise.resolve(new Headers()) }));
vi.mock("next/navigation", () => ({ usePathname: () => "/recherche" }));

const SEARCH = "/public/v1/search";
const PUBLICATIONS = "/public/v1/publications";
const ORGANIZATIONS = "/public/v1/organizations";
const org = { slug: "lokanda", name: "Communauté des piroguiers de Lokanda" };

type Query = Record<string, string | string[]>;
const props = (query: Query) => ({ searchParams: Promise.resolve(query) });
const search = async (query: Query = {}) => dom(await SearchPage(props(query)));
const value = (page: Document, name: string) =>
  page.querySelector<HTMLInputElement | HTMLSelectElement>(`[name="${name}"]`)?.value;
/** What was asked to `path`, without the page size. */
const asked = (requests: Request[], path: string) =>
  requests
    .map((request) => new URL(request.url))
    .filter((url) => url.pathname === path)
    .map((url) => {
      url.searchParams.delete("limit");
      return Object.fromEntries(url.searchParams);
    });
const api = (answers: Record<string, Answer>) =>
  stubApi({ [ORGANIZATIONS]: list([org]), ...answers });

beforeEach(() => vi.stubEnv("KIMOKO_PUBLIC_API_URL", "http://public-api:8000"));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("before a search", () => {
  it("asks for words and searches for nothing", async () => {
    const requests = api({});
    const page = await search();
    expect(requests.map((request) => new URL(request.url).pathname)).toEqual([ORGANIZATIONS]);
    expect(text(page, ".empty")[0]).toMatch(/^Saisissez un mot ou une expression\./);
    const form = page.querySelector("form");
    expect(form?.getAttribute("action")).toBe("/recherche");
    expect(form?.getAttribute("autocomplete")).toBe("off"); // "back" shows the words of the results
    expect(form?.getAttribute("method")).toBeNull(); // GET: it works without JavaScript
    expect(text(page, "option")).toEqual(["Toutes les organisations", org.name]);
    expect(await generateMetadata(props({}))).toEqual({ title: "Recherche" });
    await expectAccessible(page);
  });

  it("is offered on the home page and in the menu", async () => {
    api({ [PUBLICATIONS]: list([]) });
    const page = dom(await HomePage(props({})));
    expect(page.querySelector('form[role="search"]')?.getAttribute("action")).toBe("/recherche");
    expect(page.querySelector('input[name="q"]')).not.toBeNull();
    await expectAccessible(page);
    const bar = dom(
      <NavLinks
        links={[
          { href: "/", text: "Accueil" },
          { href: "/recherche", text: "Recherche" },
        ]}
      />,
    );
    expect(text(bar, '[aria-current="page"]')).toEqual(["Recherche"]);
  });
});

describe("words", () => {
  it("shows the pages found, with their number and the words found", async () => {
    const requests = api({
      [SEARCH]: found(
        [hit(), hit({ number: 3, title: null, date: { start: null, end: null, precision: null } })],
        64,
        "s+2/=",
      ),
    });
    const page = await search({ q: "  marché ", org: "", from: "", to: "" });
    expect(asked(requests, SEARCH)).toEqual([{ q: "marché" }]);
    expect(text(page, "h2")).toEqual(["Environ 64 pages"]);
    expect(text(page, ".folio b")).toEqual(["12", "3"]);
    expect(text(page, ".entry h3")).toEqual(["Le jour de la crue", "Page 3"]);
    expect(text(page, ".snippet")[0]).toBe("Au marché, les vendeuses");
    expect(text(page, "mark")).toEqual(["marché", "marché"]);
    expect(text(page, ".facts")[0]).toContain("Date : 1958");
    expect(text(page, ".facts")[1]).toContain("Sans date");
    expect(text(page, ".facts")[0]).toContain(org.name);
    expect(href(page, "Le jour de la crue")).toBe("/p/lokanda/paroles/12?q=march%C3%A9");
    expect(href(page, "Paroles de piroguiers")).toBe("/p/lokanda/paroles");
    expect(value(page, "q")).toBe("marché");
    expect(await generateMetadata(props({ q: "marché" }))).toEqual({
      title: "marché, recherche",
      robots: { index: false },
    });
    await expectAccessible(page);
  });

  it("leads to the page with the words typed and the other forms found", async () => {
    const snippet = "Les <mark>marchés</mark>, le <mark>Marché</mark>, les <mark>marchés</mark>";
    api({ [SEARCH]: found([hit({ snippet })], 1) });
    const link = href(await search({ q: "le marché" }), "Le jour de la crue");
    expect(link).toBe("/p/lokanda/paroles/12?q=le+march%C3%A9&formes=marches");
  });

  it("sends every filter, and keeps them in the form and in the rest of the list", async () => {
    const query = {
      q: "marché",
      org: "lokanda",
      type: "Carnet de terrain",
      category: "histoire & récits",
      from: "958",
      to: "1962",
    };
    const requests = api({ [SEARCH]: found([hit()], 21, "s2") });
    const page = await search({ ...query, cursor: "s1" });
    expect(asked(requests, SEARCH)).toEqual([
      { ...query, from: "0958-01-01", to: "1962-12-31", cursor: "s1" },
    ]);
    for (const [name, typed] of Object.entries(query)) expect(value(page, name)).toBe(typed);
    const address = (link: string | null | undefined) =>
      Object.fromEntries(new URL(link ?? "", "http://x").searchParams);
    expect(address(href(page, "Résultats suivants"))).toEqual({ ...query, cursor: "s2" });
    expect(address(href(page, "Revenir au début de la liste"))).toEqual(query);
    const without = (name: string) =>
      Object.fromEntries(Object.entries(query).filter(([key]) => key !== name));
    const removals = [...page.querySelectorAll(".kept a")].map((a) => a.getAttribute("href"));
    expect(removals.map(address)).toEqual([without("type"), without("category")]);
    // New words start a new list.
    expect(page.querySelector('[name="cursor"]')).toBeNull();
    await expectAccessible(page);
  });

  it.each([
    [1, "Environ 1 page"],
    [999, "Environ 999 pages"],
    [1000, "1 000 pages ou plus"],
  ])("never gives %i as an exact count", async (total, heading) => {
    api({ [SEARCH]: found([hit()], total) });
    expect(text(await search({ q: "x" }), "h2")[0]?.replace(/\s/g, " ")).toBe(heading);
  });

  it("says that no page was found, and offers to drop the filters", async () => {
    api({ [SEARCH]: found([], 0) });
    const page = await search({ q: "marchandage", from: "1990" });
    expect(text(page, "h2")).toEqual(["Aucune page trouvée"]);
    expect(text(page, ".empty")[0]).toContain("Les pages sans date n’apparaissent pas");
    expect(href(page, "Chercher sans les filtres")).toBe("/recherche?q=marchandage");
    await expectAccessible(page);
    expect(href(await search({ q: "marchandage" }), "Chercher sans les filtres")).toBeUndefined();
  });

  it("shows markup as the text it is", async () => {
    api({
      [SEARCH]: found(
        [
          hit({
            snippet:
              "&lt;script&gt;alert(1)&lt;/script&gt; <mark>l&#x27;eau</mark> <img src=x onerror=alert(1)> &amp;lt;",
          }),
        ],
        1,
      ),
    });
    const page = await search({ q: "eau" });
    expect(page.querySelector(".snippet script, .snippet img")).toBeNull();
    expect(text(page, ".snippet")).toEqual([
      "<script>alert(1)</script> l'eau <img src=x onerror=alert(1)> &lt;",
    ]);
  });
});

describe("filters alone", () => {
  it("lists the publications of a type", async () => {
    const requests = api({ [PUBLICATIONS]: list([publication()], "n2") });
    const page = await search({ type: "Entretiens", to: "1980" });
    expect(asked(requests, SEARCH)).toEqual([]);
    expect(asked(requests, PUBLICATIONS)).toEqual([
      { sort: "recent", type: "Entretiens", to: "1980-12-31" },
    ]);
    expect(text(page, "h2")).toEqual(["Publications correspondantes"]);
    expect(text(page, ".entry h3")).toEqual(["Paroles de piroguiers"]);
    expect(href(page, org.name)).toBe("/o/lokanda");
    expect(href(page, "Résultats suivants")).toBe("/recherche?type=Entretiens&to=1980&cursor=n2");
    expect(await generateMetadata(props({ type: "Entretiens" }))).toEqual({
      title: "Entretiens, recherche",
      robots: { index: false },
    });
    await expectAccessible(page);
  });

  it("says that no publication was found", async () => {
    api({ [PUBLICATIONS]: list([]) });
    const page = await search({ org: "lokanda" });
    expect(text(page, "h2")).toEqual(["Aucune publication trouvée"]);
    expect(text(page, ".empty")[0]).toMatch(/^Retirez un filtre/);
  });
});

describe("mistakes and failures", () => {
  it("leads back from the end of a list that has shrunk", async () => {
    api({ [SEARCH]: found([], 20), [PUBLICATIONS]: list([]) });
    for (const query of [{ q: "eau" }, { org: "lokanda" }]) {
      const page = await search({ ...query, cursor: "c" });
      expect(text(page, ".empty")).toEqual(["Aucun autre résultat dans cette liste."]);
      expect(href(page, "Revenir au début de la liste")).toBe(
        `/recherche?${new URLSearchParams(query).toString()}`,
      );
    }
  });

  it("explains a failure of the publications too", async () => {
    api({ [PUBLICATIONS]: { status: 400 } });
    const page = await search({ category: "histoire", cursor: "c" });
    expect(text(page, "h1")).toEqual(["Cette suite de liste n’est plus valable"]);
    expect(page.querySelector(".notice a")?.getAttribute("href")).toBe(
      "/recherche?category=histoire",
    );
  });

  it.each<[string, Query, string, string[]]>([
    [
      "years in the wrong order",
      { from: "1962", to: "1958" },
      "La première année doit être antérieure ou égale à la seconde.",
      ["from", "to"],
    ],
    ["a year in letters", { from: "avant" }, "Indiquez une année en chiffres", ["from"]],
    ["a year 0", { to: "0" }, "Indiquez une année en chiffres", ["to"]],
    ["a long text", { q: "é".repeat(201) }, "limitée à 200 caractères", ["q"]],
  ])("explains %s without searching", async (_name, query, message, fields) => {
    const requests = api({});
    const page = await search({ q: "marché", ...query });
    expect(asked(requests, SEARCH)).toEqual([]);
    expect(text(page, ".problem")[0]).toContain(message);
    const wrong = [...page.querySelectorAll('[aria-describedby="search-error"]')];
    expect(wrong.map((field) => field.getAttribute("name"))).toEqual(fields);
    for (const [name, typed] of Object.entries(query)) expect(value(page, name)).toBe(typed);
    await expectAccessible(page);
  });

  it("ignores what no form of the portal writes", async () => {
    const requests = api({ [SEARCH]: found([], 0) });
    await search({ q: "x", org: "../canari", type: "t".repeat(101), from: ["1", "2"] });
    expect(asked(requests, SEARCH)).toEqual([{ q: "x" }]);
  });

  it.each<[string, Answer, string, string]>([
    ["an outage", new TypeError("canari"), "Le portail ne répond pas", "?q=eau&to=1960&cursor=c"],
    ["the rate limit", { status: 429 }, "Trop de demandes", "?q=eau&to=1960&cursor=c"],
    ["a stale list", { status: 400 }, "Cette suite de liste n’est plus valable", "?q=eau&to=1960"],
  ])("explains %s and keeps the search", async (_name, answer, title, next) => {
    api({
      [SEARCH]: answer instanceof Error ? answer : { ...answer, body: { detail: "canari" } },
    });
    const query = { q: "eau", to: "1960", cursor: "c" };
    const page = await search(query);
    expect(text(page, "h1")).toEqual([title]);
    expect(page.querySelector(".notice a")?.getAttribute("href")).toBe(`/recherche${next}`);
    expect(page.documentElement.outerHTML).not.toContain("canari");
    expect(await generateMetadata(props(query))).toEqual({ title });
  });

  it("still searches when the organizations cannot be listed", async () => {
    api({ [ORGANIZATIONS]: { status: 503 }, [SEARCH]: found([hit()], 1) });
    const page = await search({ q: "eau", org: "lokanda" });
    expect(text(page, "h2")).toEqual(["Environ 1 page"]);
    expect(value(page, "org")).toBe("lokanda");
    expect((await search({ q: "eau" })).querySelector("select")).toBeNull();
  });
});

it("cuts an excerpt into text", () => {
  expect(snippetSegments("a <mark>b</mark>")).toEqual([
    { text: "a ", mark: false },
    { text: "b", mark: true },
  ]);
  expect(snippetSegments("")).toEqual([]);
});
