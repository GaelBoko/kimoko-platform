// @vitest-environment jsdom
import axe from "axe-core";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import NotFound from "../app/not-found";
import OrganizationPage, { generateMetadata } from "../app/o/[org]/page";
import HomePage, { generateMetadata as homeMetadata } from "../app/page";
import { type Answer, list, publication, stubApi } from "./fixtures";

const visitor = vi.hoisted(() => ({ headers: new Headers() }));
vi.mock("next/headers", () => ({ headers: () => Promise.resolve(visitor.headers) }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));

const PUBLICATIONS = "/public/v1/publications";
const ORGANIZATIONS = "/public/v1/organizations";
const LOKANDA = `${ORGANIZATIONS}/lokanda`;
const org = { slug: "lokanda", name: "Communauté des piroguiers de Lokanda" };

function dom(element: ReactNode): Document {
  document.documentElement.lang = "fr";
  document.title = "x";
  document.body.innerHTML = renderToStaticMarkup(<main>{element}</main>);
  return document;
}
const home = async (query = {}) => dom(await HomePage({ searchParams: Promise.resolve(query) }));
const organization = async (query = {}) =>
  dom(
    await OrganizationPage({
      params: Promise.resolve({ org: "lokanda" }),
      searchParams: Promise.resolve(query),
    }),
  );
const text = (node: ParentNode | null, selector: string) =>
  [...(node?.querySelectorAll(selector) ?? [])].map((found) => found.textContent?.trim());
const href = (node: Document, label: string) =>
  [...node.querySelectorAll("a")].find((link) => link.textContent === label)?.getAttribute("href");

async function expectAccessible(page: Document) {
  const { violations } = await axe.run(page, {
    rules: { "color-contrast": { enabled: false } }, // no layout in jsdom
  });
  expect(violations.map((violation) => violation.id)).toEqual([]);
}

beforeEach(() => {
  visitor.headers = new Headers({ "x-forwarded-for": "203.0.113.7", cookie: "secret=1" });
  vi.stubEnv("KIMOKO_PUBLIC_API_URL", "http://public-api:8000");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("home", () => {
  it("shows the recent publications and the organizations", async () => {
    stubApi({
      [PUBLICATIONS]: list([
        publication(),
        publication({
          slug: "plans",
          title: "Plans",
          description: null,
          doc_type: null,
          date: { start: null, end: null, precision: null },
          public_page_count: 1,
        }),
      ]),
      [ORGANIZATIONS]: list([org]),
    });
    const page = await home();
    expect(text(page, "h1")).toEqual([
      "Kimoko commence par la source et se poursuit par la conversation.",
    ]);
    expect(text(page, ".entry h3")).toEqual(["Paroles de piroguiers", "Plans"]);
    expect(text(page, ".folio")[0]).toBe("11 déc. 2026");
    expect(text(page, ".facts")[0]).toContain("Document : 1974");
    expect(text(page, ".facts")[0]).toContain("17 pages publiées");
    expect(text(page, ".facts")[1]).toContain("Document sans date");
    expect(text(page, ".facts")[1]).toContain("1 page publiée");
    // The address that the API and OAI-PMH write.
    expect(href(page, "Paroles de piroguiers")).toBe("/p/lokanda/paroles");
    expect(href(page, org.name)).toBe("/o/lokanda");
    await expectAccessible(page);
  });

  it("says that nothing is published yet", async () => {
    stubApi({ [PUBLICATIONS]: list([]), [ORGANIZATIONS]: list([]) });
    const page = await home();
    expect(text(page, ".empty")[0]).toMatch(/^Aucune publication pour le moment/);
    expect(text(page, "h2")).toEqual(["Publications récentes"]);
    await expectAccessible(page);
  });

  it("follows the cursors of the two lists", async () => {
    const requests = stubApi({
      [PUBLICATIONS]: list([publication()], "p+2/="),
      [ORGANIZATIONS]: list([org], "o2"),
    });
    const page = await home({ cursor: "p1", organizations: "o1" });
    const asked = requests.map((request) => new URL(request.url).searchParams.get("cursor"));
    expect(asked).toEqual(["p1", "o1"]);
    expect(href(page, "Publications plus anciennes")).toBe("/?cursor=p%2B2%2F%3D");
    expect(href(page, "Revenir au début de la liste")).toBe("/");
    expect(href(page, "Organisations suivantes")).toBe("/?cursor=p1&organizations=o2");
  });

  it("gives the visitor's address to the API, keeps no copy and sends nothing else", async () => {
    const requests = stubApi({ [PUBLICATIONS]: list([]), [ORGANIZATIONS]: list([]) });
    await home();
    expect(requests).toHaveLength(2);
    for (const request of requests) {
      expect(new URL(request.url).origin).toBe("http://public-api:8000");
      expect(request.headers.get("x-forwarded-for")).toBe("203.0.113.7");
      expect(request.headers.has("cookie")).toBe(false);
      expect(request.cache).toBe("no-store");
    }
  });

  it.each<[string, Answer, string, string]>([
    ["an outage", new TypeError("canari-reseau"), "Le portail ne répond pas", "/?cursor=c"],
    ["a 503", { status: 503 }, "Le portail ne répond pas", "/?cursor=c"],
    ["the rate limit", { status: 429 }, "Trop de demandes", "/?cursor=c"],
    ["a stale cursor", { status: 400 }, "Cette suite de liste n’est plus valable", "/"],
  ])("explains %s", async (_name, answer, title, next) => {
    stubApi({
      [PUBLICATIONS]:
        answer instanceof Error ? answer : { ...answer, body: { detail: "canari-serveur" } },
      [ORGANIZATIONS]: list([org]),
    });
    const page = await home({ cursor: "c" });
    expect(text(page, "h1")).toEqual([title]);
    expect(page.querySelector(".notice a")?.getAttribute("href")).toBe(next);
    expect(page.querySelector('meta[name="robots"]')?.getAttribute("content")).toBe("noindex");
    expect(page.documentElement.outerHTML).not.toContain("canari");
    expect(await homeMetadata({ searchParams: Promise.resolve({}) })).toEqual({ title });
    await expectAccessible(page);
  });
});

describe("organization", () => {
  it("sorts by the date of the document and shows its year in the margin", async () => {
    const requests = stubApi({
      [LOKANDA]: { body: { ...org, presentation: { motto: "canari-profil" } } },
      [PUBLICATIONS]: list(
        [
          publication(),
          publication({ slug: "x", date: { start: null, end: null, precision: "undated" } }),
        ],
        "n2",
      ),
    });
    const page = await organization({ sort: "date" });
    const query = new URL(requests.find((r) => r.url.includes("/publications?"))?.url ?? "");
    expect(query.searchParams.get("org")).toBe("lokanda");
    expect(query.searchParams.get("sort")).toBe("date");
    expect(text(page, "h1")).toEqual([org.name]);
    expect(text(page, ".folio")).toEqual(["1974", "Sans date"]);
    expect(text(page, "[aria-current]")).toEqual(["Date du document"]);
    expect(href(page, "Titre")).toBe("/o/lokanda?sort=title");
    expect(href(page, "Publications suivantes")).toBe("/o/lokanda?sort=date&cursor=n2");
    // The format of the public profile is not defined: nothing of it is shown.
    expect(page.documentElement.outerHTML).not.toContain("canari");
    await expectAccessible(page);
  });

  it("falls back to the default order on an unknown one", async () => {
    const requests = stubApi({
      [LOKANDA]: { body: { ...org, presentation: {} } },
      [PUBLICATIONS]: list([publication()]),
    });
    await organization({ sort: "canari" });
    expect(requests.some((request) => request.url.includes("canari"))).toBe(false);
  });

  it("is not found when the API does not know it", async () => {
    stubApi({ [LOKANDA]: { status: 404 }, [PUBLICATIONS]: list([]) });
    await expect(organization()).rejects.toThrow("NEXT_NOT_FOUND");
  });

  it("offers the start of the list on a stale cursor", async () => {
    stubApi({ [LOKANDA]: { body: { ...org, presentation: {} } }, [PUBLICATIONS]: { status: 400 } });
    const page = await organization({ sort: "title", cursor: "old" });
    expect(href(page, "Revenir au début de la liste")).toBe("/o/lokanda?sort=title");
  });

  it("says that it has nothing published", async () => {
    stubApi({ [LOKANDA]: { body: { ...org, presentation: {} } }, [PUBLICATIONS]: list([]) });
    expect(text(await organization(), ".empty")).toEqual([
      "Cette organisation n’a aucune publication pour le moment.",
    ]);
  });

  it.each([
    [429, "Trop de demandes"],
    [503, "Le portail ne répond pas"],
  ])("explains a %s of its publications, in the page and in the tab", async (status, title) => {
    stubApi({ [LOKANDA]: { body: { ...org, presentation: {} } }, [PUBLICATIONS]: { status } });
    expect(text(await organization(), "h1")).toEqual([title]);
    const props = {
      params: Promise.resolve({ org: "lokanda" }),
      searchParams: Promise.resolve({}),
    };
    expect(await generateMetadata(props)).toEqual({ title });
  });

  it("ignores a repeated parameter", async () => {
    const requests = stubApi({
      [LOKANDA]: { body: { ...org, presentation: {} } },
      [PUBLICATIONS]: list([publication()]),
    });
    await organization({ sort: ["title", "date"], cursor: ["a", "b"] });
    const query = new URL(requests.find((r) => r.url.includes("/publications?"))?.url ?? "");
    expect(query.search).toBe("?sort=recent&limit=20&org=lokanda");
  });

  it("puts its name in the title of the tab", async () => {
    stubApi({
      [LOKANDA]: { body: { ...org, presentation: {} } },
      [PUBLICATIONS]: list([publication()]),
    });
    const props = {
      params: Promise.resolve({ org: "lokanda" }),
      searchParams: Promise.resolve({}),
    };
    expect(await generateMetadata(props)).toEqual({ title: org.name });
  });
});

it("leads back home from an unknown address", async () => {
  const page = dom(<NotFound />);
  expect(text(page, "h1")).toEqual(["Page introuvable"]);
  expect(href(page, "Aller à l’accueil")).toBe("/");
  await expectAccessible(page);
});
