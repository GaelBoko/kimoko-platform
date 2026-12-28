// E12.5a: "Sur le portail", for whoever reads the document.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { pageRuns } from "../../src/features/publication/portal";
import { problem } from "../importsFixtures";
import { expectAccessible, json, resetBetweenTests, setNetwork } from "../support";
import { P1, P2, REQ, request } from "./fixtures";
import {
  event,
  facts,
  NONE,
  open,
  page,
  portal,
  PUB,
  type Publication,
  publication,
  REASON,
  reads,
  SCREEN,
  URL_PUBLIC,
  withdrawn,
} from "./portalWorld";

resetBetweenTests();
afterEach(() => setNetwork(true));

describe("Sur le portail (E12.5a)", () => {
  it("published, its author: the facts, the link to the portal, then the request below", async () => {
    const fetch = open(SCREEN);
    expect(await facts()).toEqual({
      "Titre public": "Carnets du marché",
      "Publiée le": "12 décembre 2026",
      "Pages publiées": "7 pages : 1 à 4 et 6 à 8. Page 3 : en partie.",
      Licence: "CC BY-NC 4.0 : réutilisation non commerciale en citant l'auteur",
      Téléchargement: "Consultation seule",
      "Fin de la publication": "31 mars 2027",
      "Pages archivées plus tard": "Incluses, après contrôle",
    });
    const link = (await portal()).getByRole("link", {
      name: "Voir sur le portail (nouvel onglet)",
    });
    expect(link.getAttribute("href")).toBe(URL_PUBLIC);
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(await screen.findByRole("heading", { name: "Ce qui sera publié" })).toBeTruthy();
    // Said once; no history needed; no action of the parts to come, no form.
    expect(screen.getAllByText("Publiée", { exact: true })).toHaveLength(1);
    expect(reads(fetch, "/history")).toBe(0);
    const buttons = within(screen.getByRole("main")).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual([
      "Modifier les options",
      "Retirer la publication",
    ]);
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    await waitFor(() => expect(document.title).toContain("Publier « Mouyondzi »"));
    await expectAccessible();
  });

  it("a selection: nothing said of the pages archived later", async () => {
    open(SCREEN, {
      request: { scope: [{ type: "page", page_id: P1, excluded: false }] },
    });
    expect(Object.keys(await facts())).not.toContain("Pages archivées plus tard");
  });

  it("no usable address: no link", async () => {
    open(SCREEN, { publications: [publication({ public_url: null, license: null })] });
    expect((await facts()).Licence).toBe("Aucune licence choisie");
    expect((await portal()).queryByRole("link")).toBeNull();
  });

  it("suspended: the last suspension and its reason, no link, who may resume", async () => {
    open(SCREEN, {
      publications: [publication({ state: "suspended" })],
      history: [
        event("SUSPENDED", "14", { reason: "Ancien motif." }),
        event("RESUMED", "15"),
        event("SUSPENDED", "20", { reason: REASON }),
      ],
    });
    const read = await facts();
    expect(read["Suspendue le"]).toBe("20 décembre 2026");
    expect(read.Motif).toBe(REASON);
    expect(read).not.toHaveProperty("Pages publiées");
    const section = await portal();
    expect(section.getByText(/Seul un administrateur peut la reprendre\./)).toBeTruthy();
    expect(section.queryByRole("link")).toBeNull();
    await expectAccessible();
  });

  it("a reader: no reason given, no line and no error; neither form nor request below", async () => {
    const fetch = open(SCREEN, {
      author: false,
      publications: [publication({ state: "suspended", can: NONE })],
      history: [event("SUSPENDED", "20")],
    });
    const read = await facts();
    expect(read["Suspendue le"]).toBe("20 décembre 2026");
    expect(read).not.toHaveProperty("Motif");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Ce qui sera publié" })).toBeNull();
    expect(reads(fetch, REQ)).toBe(0);
  });

  it("the history cannot be read: said, tried again, the rest stays", async () => {
    let down = true;
    open(SCREEN, {
      publications: [withdrawn()],
      history: [event("WITHDRAWN", "28", { reason: REASON })],
      answer: (path) => (down && path.endsWith("/history") ? problem(503, "DOWN") : null),
    });
    const alert = await screen.findByText(/La date et le motif n'ont pas pu être chargés/);
    expect((await facts())["Retirée le"]).toBe("28 décembre 2026");
    down = false;
    fireEvent.click(within(alert.parentElement as HTMLElement).getByRole("button"));
    expect(await screen.findByText(REASON)).toBeTruthy();
  });

  it("withdrawn, by its request: a new one can be prepared, on a blank form", async () => {
    open(`${SCREEN}?request=${REQ}`, {
      publications: [withdrawn()],
      history: [event("WITHDRAWN", "28", { reason: REASON })],
    });
    expect(await facts()).toEqual({
      "Titre public": "Carnets du marché",
      "Publiée le": "12 décembre 2026",
      "Retirée le": "28 décembre 2026",
      Motif: REASON,
    });
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "Préparer une publication" }));
    const title = await screen.findByLabelText<HTMLInputElement>(/^Titre public/);
    expect(title.value).toBe("");
    expect((await portal()).getByText("Retirée")).toBeTruthy();
    // The form is there: the link that leads to it is not.
    expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
    await expectAccessible();
  });

  it("expired: when, without reading the history", async () => {
    const fetch = open(SCREEN, {
      author: false,
      publications: [publication({ state: "expired", ended_at: "2026-12-27T10:00:00Z" })],
    });
    expect((await facts())["Expirée le"]).toBe("27 décembre 2026");
    expect(screen.queryByText(/préparez une nouvelle demande/)).toBeNull();
    expect(reads(fetch, "/history")).toBe(0);
  });

  it("several: the active one, even behind a page of later ones", async () => {
    const old = publication({ public_title: "En ligne" });
    open(SCREEN, {
      author: false,
      publications: [old],
      answer: (path, url) =>
        path !== "/api/v1/publications"
          ? null
          : url.searchParams.get("cursor") === null
            ? json({ items: [withdrawn({ id: P1 })], next_cursor: "next" })
            : json({ items: [old], next_cursor: null }),
    });
    expect((await facts())["Titre public"]).toBe("En ligne");
  });

  it("several, none active: the latest", async () => {
    open(SCREEN, {
      author: false,
      publications: [withdrawn({ public_title: "Seconde" }), withdrawn({ id: P1 })],
    });
    expect((await facts())["Titre public"]).toBe("Seconde");
  });
});

describe("Sur le portail: rights, failures and the network (E12.5a)", () => {
  it("an archivist who may change the publication reads its request, never a form", async () => {
    open(SCREEN, { author: false, canUpdate: true });
    expect(await screen.findByRole("heading", { name: "Ce qui sera publié" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Enregistrer/ })).toBeNull();
  });

  it("no publication, not the author: said, without a form", async () => {
    open(SCREEN, { author: false, canUpdate: true, publications: [] });
    expect(await screen.findByText("Ce document n'est pas publié.")).toBeTruthy();
    expect(
      screen.getByText("Seul l'auteur du document peut préparer sa publication."),
    ).toBeTruthy();
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    await expectAccessible();
  });

  it("the list cannot be read: no form and no « pas publié »; Réessayer reads it", async () => {
    let down = true;
    open(SCREEN, {
      answer: (path) => (down && path === "/api/v1/publications" ? problem(503, "DOWN") : null),
    });
    expect(await screen.findByText(/La publication n'a pas pu être chargée/)).toBeTruthy();
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    expect(screen.queryByText(/n'est pas publié/)).toBeNull();
    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    expect((await facts())["Titre public"]).toBe("Carnets du marché");
  });

  it("404 on the publication: not found, nothing to try again", async () => {
    open(SCREEN, {
      author: false,
      answer: (path) => (path.endsWith(PUB) ? problem(404, "NOT_FOUND") : null),
    });
    expect(await screen.findByText(/Cette publication est introuvable/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("403 MFA_REQUIRED: the banner alone speaks", async () => {
    open(SCREEN, {
      author: false,
      answer: (path) => (path === "/api/v1/publications" ? problem(403, "MFA_REQUIRED") : null),
    });
    expect(
      await screen.findByRole("button", { name: "Se reconnecter avec un second facteur" }),
    ).toBeTruthy();
    await waitFor(() => expect(screen.queryByText(/Chargement/)).toBeNull());
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.queryByText(/n'est pas publié/)).toBeNull();
  });

  it("offline: what was read stays, the link opens nothing", async () => {
    open(SCREEN);
    await facts();
    setNetwork(false);
    const off = await (await portal()).findByRole("link", { name: "Voir sur le portail" });
    expect(off.getAttribute("aria-disabled")).toBe("true");
    expect(off.hasAttribute("href")).toBe(false);
    expect(
      document.getElementById(off.getAttribute("aria-describedby") ?? "")?.textContent,
    ).toContain("la dernière version chargée");
    expect((await facts())["Titre public"]).toBe("Carnets du marché");
    await expectAccessible();
  });
});

it.each([
  ["on the state: it goes to the section", true],
  ["elsewhere: it stays, the change is announced", false],
])(
  "published while shown, the focus %s",
  async (_name, onState) => {
    const publications: Publication[] = [];
    let state = "ready";
    open(`${SCREEN}?request=${REQ}`, {
      answer: (path) => {
        if (path === "/api/v1/publications")
          return json({ items: publications, next_cursor: null });
        if (path.endsWith(PUB)) return json(publication(), 200, { ETag: '"p1"' });
        return path.endsWith(REQ) ? json(request({ state }), 200, { ETag: `"${state}"` }) : null;
      },
    });
    const ready = await screen.findByText("Prête", { exact: true });
    const back = screen.getByRole("link", { name: /Retour au document/ });
    (onState ? (ready.closest("p") as HTMLElement) : back).focus();
    publications.push(publication());
    state = "published";
    // The real delay of the polling (5 s).
    const section = await screen.findByRole(
      "region",
      { name: "Sur le portail" },
      { timeout: 9_000 },
    );
    if (onState) {
      await waitFor(() => expect(document.activeElement?.textContent).toBe("Publiée"));
      expect(section.contains(document.activeElement)).toBe(true);
    } else {
      const said = await screen.findByText(/Sur le portail : Publiée/);
      expect(said.closest("[role='status']")).toBeTruthy();
      expect(document.activeElement).toBe(back);
    }
  },
  20_000,
);

describe("Sur le portail: what goes with a failure or another request (E12.5a, QA)", () => {
  const isRequests = (path: string) => path === "/api/v1/publication-requests";
  const isList = (path: string) => path === "/api/v1/publications";
  const down = () => problem(503, "DOWN");
  const ended = {
    publications: [withdrawn()],
    history: [event("WITHDRAWN", "28", { reason: REASON })],
  };
  const prepare = () => screen.queryByRole("link", { name: "Préparer une publication" });

  it("withdrawn, another request under way: leads to it, prepares none", async () => {
    open(`${SCREEN}?request=${REQ}`, {
      ...ended,
      answer: (path) =>
        isRequests(path) ? json({ items: [request({ id: P2 })], next_cursor: null }) : null,
    });
    const link = await screen.findByRole("link", { name: "Voir la demande de publication" });
    expect(link.getAttribute("href")).toBe(`${SCREEN}?request=${P2}`);
    expect(prepare()).toBeNull();
    expect(screen.queryByText(/préparez une nouvelle demande/)).toBeNull();
  });

  it("the requests cannot be read: « Préparer » stays", async () => {
    open(`${SCREEN}?request=${REQ}`, {
      ...ended,
      answer: (path) => (isRequests(path) ? problem(404, "NOT_FOUND") : null),
    });
    await waitFor(() => expect(prepare()).toBeTruthy());
  });

  it("nothing is offered before the requests are read", async () => {
    const fetch = open(`${SCREEN}?request=${REQ}`, ended);
    const answer = fetch.getMockImplementation();
    fetch.mockImplementation((r: Request) =>
      isRequests(new URL(r.url).pathname)
        ? new Promise<Response>(() => undefined)
        : (answer?.(r) as Promise<Response>),
    );
    await waitFor(() => expect(reads(fetch, "/publication-requests")).toBe(1));
    await waitFor(() => expect(reads(fetch, "/history")).toBe(1));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(prepare()).toBeNull();
  });

  it("the requests are not read for a publication in force, nor for a reader", async () => {
    const author = open(SCREEN);
    await facts();
    expect(reads(author, "/publication-requests")).toBe(0);
    cleanup();
    const reader = open(SCREEN, { ...ended, author: false });
    await facts();
    expect(reads(reader, "/publication-requests")).toBe(0);
  });

  it.each([
    ["list", "/api/v1/publications"],
    ["publication", `/api/v1/publications/${PUB}`],
    ["history", `/api/v1/publications/${PUB}/history`],
  ])("Réessayer (%s) gives its focus to the section", async (_name, failing) => {
    let failed = true;
    open(SCREEN, {
      ...ended,
      author: false,
      answer: (path) => (failed && path === failing ? down() : null),
    });
    const button = await screen.findByRole("button", { name: "Réessayer" });
    failed = false;
    button.focus();
    fireEvent.click(button);
    expect(await screen.findByText(REASON)).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sur le portail" }));
  });

  it("the section goes after Réessayer: the title takes the focus", async () => {
    let failed = true;
    open(SCREEN, {
      author: false,
      publications: [],
      answer: (path) => (failed && isList(path) ? down() : null),
    });
    const button = await screen.findByRole("button", { name: "Réessayer" });
    failed = false;
    button.focus();
    fireEvent.click(button);
    await screen.findByText("Ce document n'est pas publié.");
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
  });

  it.each([
    ["list", "/api/v1/publications"],
    ["publication", `/api/v1/publications/${PUB}`],
    ["history", `/api/v1/publications/${PUB}/history`],
  ])("Réessayer (%s) asks for a second factor: the banner takes the focus", async (_n, failing) => {
    let answer = down;
    open(SCREEN, {
      ...ended,
      author: false,
      answer: (path) => (path === failing ? answer() : null),
    });
    const button = await screen.findByRole("button", { name: "Réessayer" });
    answer = () => problem(403, "MFA_REQUIRED");
    button.focus();
    fireEvent.click(button);
    const banner = await screen.findByRole("button", {
      name: "Se reconnecter avec un second facteur",
    });
    await waitFor(() => expect(document.activeElement).toBe(banner));
  });

  it("a focus moved elsewhere before the answer stays there", async () => {
    let failed = true;
    open(SCREEN, {
      ...ended,
      author: false,
      answer: (path) => (failed && path.endsWith("/history") ? down() : null),
    });
    const button = await screen.findByRole("button", { name: "Réessayer" });
    const back = screen.getByRole("link", { name: /Retour au document/ });
    back.focus();
    failed = false;
    fireEvent.click(button);
    expect(await screen.findByText(REASON)).toBeTruthy();
    expect(document.activeElement).toBe(back);
  });

  it.each([
    [403, "FORBIDDEN_ACTION", 1],
    [404, "NOT_FOUND", 1],
    [403, "MFA_REQUIRED", 0],
  ])("history refused (%i %s): no word of the connection", async (status, code, said) => {
    open(SCREEN, {
      ...ended,
      author: false,
      answer: (path) => (path.endsWith("/history") ? problem(status, code) : null),
    });
    expect((await facts())["Retirée le"]).toBe("28 décembre 2026");
    expect(screen.queryByText(/Vérifiez votre connexion/)).toBeNull();
    const sentence = "Le détail de ce changement d'état n'est pas disponible.";
    expect(screen.queryAllByText(sentence)).toHaveLength(said);
    // The banner, or the sentence: one voice.
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("offline, never read: no loading without end under the section", async () => {
    const cuts: (() => void)[] = [];
    const fetch = open(`${SCREEN}?request=${REQ}`);
    const answer = fetch.getMockImplementation();
    // Cut off while read: they fail once the network is gone, then wait for it.
    fetch.mockImplementation((r: Request) =>
      /publication|\/pages$/.test(new URL(r.url).pathname)
        ? new Promise<Response>((_resolve, reject) => {
            cuts.push(() => reject(new TypeError("Failed to fetch")));
          })
        : (answer?.(r) as Promise<Response>),
    );
    await screen.findByRole("heading", { level: 1, name: "Publier « Mouyondzi »" });
    await waitFor(() => expect(cuts).toHaveLength(3));
    setNetwork(false);
    for (const cut of cuts) cut();
    expect(await screen.findByText(/La publication s'affichera au retour du réseau/)).toBeTruthy();
    expect(screen.queryByText(/Chargement/)).toBeNull();
  });

  it("offline, nothing published, the pages never read: says why, not a loading without end", async () => {
    const cuts: (() => void)[] = [];
    const fetch = open(SCREEN, { publications: [] });
    const answer = fetch.getMockImplementation();
    fetch.mockImplementation((r: Request) =>
      new URL(r.url).pathname.endsWith("/pages")
        ? new Promise<Response>((_resolve, reject) => {
            cuts.push(() => reject(new TypeError("Failed to fetch")));
          })
        : (answer?.(r) as Promise<Response>),
    );
    await screen.findByRole("heading", { level: 1, name: "Publier « Mouyondzi »" });
    await waitFor(() => expect(reads(fetch, "/publications")).toBe(1));
    setNetwork(false);
    for (const cut of cuts) cut();
    expect(
      await screen.findByText(/reconnectez-vous au réseau pour ouvrir cet écran/),
    ).toBeTruthy();
    expect(screen.queryByText(/Chargement/)).toBeNull();
  });

  it("scope not readable: « Incluses » is not said, « Non incluses » is", async () => {
    const later = "Pages archivées plus tard";
    open(SCREEN, { author: false, publications: [publication({ can: NONE })] });
    expect(await facts()).not.toHaveProperty(later);
    cleanup();
    open(SCREEN, {
      author: false,
      publications: [publication({ can: NONE, include_future_pages: false })],
    });
    expect((await facts())[later]).toBe("Non incluses");
  });
});

it("runs of pages: sorted, two in a row apart, withdrawn ones out", () => {
  const pages = [9, 1, 2, 4, 5, 6].map((n) => page(n));
  expect(pageRuns([...pages, page(7, { withdrawn_at: "2026-12-20T10:00:00Z" })])).toEqual([
    [1, 1],
    [2, 2],
    [4, 6],
    [9, 9],
  ]);
});
