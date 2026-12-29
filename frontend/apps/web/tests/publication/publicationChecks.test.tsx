// E10.5b: section 4 of the publication screen, the checks: results, recheck, lifting a doubt.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { DOC, documentsApi, page } from "../documentsFixtures";
import { problem } from "../importsFixtures";
import {
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "../support";
import { check, checkRun, P1, P2, publicationApi, REQ, request } from "./fixtures";

resetBetweenTests();

type Req = ReturnType<typeof request>;
type Result = ReturnType<typeof check>;
type Answer = (req: Request, path: string) => Response | null;

const PATH = `/documents/${DOC}/publication?request=${REQ}`;
const REQUEST_PATH = `/api/v1/publication-requests/${REQ}`;
const CAN = { update: false, submit: false, cancel: true, authorize: true, recheck: true };
const NO_RIGHT = { ...CAN, authorize: false, recheck: false };
const B1 = "0193a000-0000-7000-8000-0000000000b1";

/** The screen on a request read by `read` (each GET); `answer` takes the writes first. */
function open(read: Req | (() => Req), answer: Answer = () => null) {
  const current = typeof read === "function" ? read : () => read;
  const fetch = serve(
    publicationApi((req, path) => {
      const custom = answer(req, path);
      if (custom !== null) return custom;
      if (path === REQUEST_PATH && req.method === "GET") {
        return json(current(), 200, { ETag: '"r1"' });
      }
      if (path === "/api/v1/publication-requests") {
        return json({ items: [current()], next_cursor: null });
      }
      return null;
    }),
  );
  window.history.replaceState(null, "", PATH);
  renderApp(fakeClient(signedIn()), PATH);
  return fetch;
}

const calls = (fetch: ReturnType<typeof serve>, method: string, end: string) =>
  fetch.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === method && new URL(r.url).pathname.endsWith(end));
const reads = (fetch: ReturnType<typeof serve>) => calls(fetch, "GET", REQUEST_PATH).length;
const writes = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.filter(([r]) => r.method !== "GET");

function network(online: boolean) {
  vi.stubGlobal("navigator", { ...navigator, onLine: online });
  act(() => {
    window.dispatchEvent(new Event(online ? "online" : "offline"));
  });
}
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

// The results of a campaign, in the server's order (policy code, then id): the screen sorts.
const consent = () =>
  check("consent.required", "failed", {
    target: { type: "block", page_number: 1, block_position: 1 },
    details: { sensitivity: "identifiable_person", reason: "NO_VALID_CONSENT" },
  });
const pii = (patch: Partial<Result> = {}) =>
  check("privacy.pii", "uncertain", {
    target: { type: "block", page_number: 2, block_position: 2 },
    details: { entity_types: ["PHONE_NUMBER"] },
    overridable: true,
    ...patch,
  });
const legibility = () =>
  check("quality.legibility", "failed", {
    severity: "warning",
    target: { type: "page", number: 2 },
    details: { reason: "LOW_QUALITY" },
  });
const signatures = () => check("privacy.signatures", "skipped", { severity: "warning" });
const antivirus = () => check("security.antivirus", "error", { target: { type: "file" } });
const passed = (unsourced = 0) => [
  check("integrity.archived", "passed"),
  check("integrity.hash", "passed", { target: { type: "page", number: 1 } }),
  check("integrity.hash", "passed", { target: { type: "page", number: 2 } }),
  check("sources.unsourced", "passed", {
    severity: "info",
    details: { unsourced_blocks: unsourced },
  }),
];
const usual = (piiPatch: Partial<Result> = {}) => [
  consent(),
  ...passed(),
  pii(piiPatch),
  signatures(),
  legibility(),
  antivirus(),
];
const ORDER = [
  "Consentements",
  "Données personnelles",
  "Fichiers sains",
  "Lisibilité",
  "Signatures manuscrites",
];

const withRun = (state: string, results: Result[], patch: Partial<Req> = {}) =>
  request({
    state,
    license: "CC-BY-4.0",
    can: state === "needs_correction" ? CAN : NO_RIGHT,
    last_check_run: checkRun(results),
    ...patch,
  });
const needsCorrection = (results: Result[] = usual(), patch: Partial<Req> = {}) =>
  withRun("needs_correction", results, patch);

const heading = () => screen.findByRole("heading", { level: 2, name: "Contrôles" });
const table = () => screen.getByRole("table", { name: "Résultat des contrôles" });
const cards = () => screen.getAllByRole("list", { name: "Contrôles" })[0] as HTMLElement;
const tableRules = () =>
  within(table())
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent);
const cardRules = () =>
  within(cards())
    .getAllByRole("heading", { level: 3 })
    .map((title) => title.textContent);
/** The row of the table whose rule is `name` (the first, if several). */
const row = (name: string) =>
  within(table()).getAllByRole("rowheader", { name })[0]?.closest("tr") as HTMLElement;
const status = () =>
  screen.getAllByRole("status").filter((region) => region.classList.contains("pub-live"));
/** Wide (table) or narrow (cards); `change` moves the width as the browser would. */
function viewport(wide: boolean) {
  let matches = wide;
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", (media: string) => ({
    get matches() {
      return matches;
    },
    media,
    addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
  }));
  return {
    change(next: boolean) {
      matches = next;
      act(() => {
        for (const listener of listeners) listener();
      });
    },
  };
}
const liftButtons = () => screen.queryAllByRole("button", { name: /^Décider : lever le doute/ });

describe("checks: reading the results (E10.5b)", () => {
  it("needs correction, wide screen: the table only, words, summary, fold", async () => {
    open(needsCorrection());
    await heading();
    await waitFor(() => expect(tableRules()).toEqual(ORDER));
    expect(screen.queryByRole("list", { name: "Contrôles" })).toBeNull();
    const first = within(row("Consentements"));
    expect(first.getByText("Bloquant")).toBeTruthy();
    expect(first.getByText("Échec")).toBeTruthy();
    expect(first.getByText("Page 1, bloc 1")).toBeTruthy();
    expect(within(row("Signatures manuscrites")).getByText("Avertissement")).toBeTruthy();
    expect(within(row("Signatures manuscrites")).getByText("Non exécuté")).toBeTruthy();
    expect(screen.getByText("3 règles réussies sur 8")).toBeTruthy();
    // The header counts the blocking points still to correct.
    expect(screen.getByText("3 points à corriger avant la publication.")).toBeTruthy();

    const fold = screen.getByRole("button", { name: "Afficher les 3 règles réussies" });
    expect(fold.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(fold);
    const hide = screen.getByRole("button", { name: "Masquer les règles réussies" });
    expect(hide.getAttribute("aria-expanded")).toBe("true");
    const controlled = document.getElementById(hide.getAttribute("aria-controls") ?? "");
    expect(controlled?.tagName).toBe("TBODY");
    expect(tableRules()).toEqual([...ORDER, "Pages archivées", "Empreintes conformes", "Sources"]);
    expect(within(row("Empreintes conformes")).getByText("Tout le périmètre")).toBeTruthy();
    expect(within(row("Empreintes conformes")).getByText("Réussi")).toBeTruthy();
    // QA 7: the table scrolls in a region reachable with the keyboard.
    const region = screen.getByRole("region", { name: "Résultat des contrôles" });
    expect(region.getAttribute("tabindex")).toBe("0");
    expect(region.contains(table())).toBe(true);
  });

  it("needs correction, narrow screen: the cards only, same order; follows a change of width", async () => {
    const media = viewport(false);
    open(needsCorrection());
    await heading();
    await waitFor(() => expect(cardRules()).toEqual(ORDER));
    expect(screen.queryByRole("table")).toBeNull();
    expect(within(cards()).getAllByRole("listitem")).toHaveLength(5);
    const fold = screen.getByRole("button", { name: "Afficher les 3 règles réussies" });
    fireEvent.click(fold);
    expect(document.getElementById(fold.getAttribute("aria-controls") ?? "")?.tagName).toBe("UL");
    expect(liftButtons()).toHaveLength(1);
    media.change(true);
    await waitFor(() => expect(tableRules().slice(0, 5)).toEqual(ORDER));
    expect(screen.queryByRole("list", { name: "Contrôles" })).toBeNull();
  });

  it("INV-11: an error, a doubt, a check not run or an unknown result is never « Réussi »", async () => {
    open(needsCorrection([...usual(), check("scope.exact", "maybe")]));
    await heading();
    const rows = within(table()).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(6);
    for (const line of rows) {
      expect(within(line).queryByText("Réussi")).toBeNull();
      expect(line.querySelector(".pub-outcome-ok")).toBeNull();
    }
    expect(within(row("Contenu conforme au périmètre")).getByText("Résultat inconnu")).toBeTruthy();
    expect(within(row("Fichiers sains")).getByText("Erreur de contrôle")).toBeTruthy();
    expect(within(row("Données personnelles")).getByText("Doute à lever")).toBeTruthy();
  });

  it("a doubt lifted: « Doute levé », never folded nor counted as passed", async () => {
    open(needsCorrection(usual({ overridden: true, overridable: false })));
    await heading();
    const lifted = row("Données personnelles");
    expect(within(lifted).getByText("Doute levé")).toBeTruthy();
    expect(lifted.querySelector(".pub-outcome-ok")).toBeNull();
    expect(
      within(lifted).getByText(
        "Une personne habilitée a décidé de publier malgré le doute. Ce n'est pas un « Réussi ».",
      ),
    ).toBeTruthy();
    expect(screen.getByText("3 règles réussies sur 8 · 1 doute levé")).toBeTruthy();
    // Sorted after the other blocking outcomes.
    expect(tableRules()).toEqual([
      "Consentements",
      "Fichiers sains",
      "Données personnelles",
      "Lisibilité",
      "Signatures manuscrites",
    ]);
  });

  it("lifting is offered only in needs_correction with the right; said reserved without it", async () => {
    open(needsCorrection());
    await heading();
    expect(liftButtons().map((b) => b.getAttribute("aria-label"))).toEqual([
      "Décider : lever le doute, Données personnelles, Page 2, bloc 2",
    ]);
    expect(liftButtons()[0]?.textContent).toBe("Décider : lever le doute");
  });

  it("overridable without the right: no button, who may", async () => {
    open(needsCorrection(usual(), { can: NO_RIGHT }));
    await heading();
    expect(liftButtons()).toHaveLength(0);
    expect(
      screen.getAllByText("Seul l'auteur du document ou un administrateur peut lever ce doute."),
    ).toHaveLength(1);
  });

  it("one live region on the screen: the scope summary is not one while read only", async () => {
    open(needsCorrection());
    await heading();
    const live = [...document.querySelectorAll("[aria-live], [role='status']")];
    expect(live).toEqual(status());
  });

  it("many results: the first 50, then « Afficher 10 autres résultats », the focus on the first added", async () => {
    const many = Array.from({ length: 60 }, (_, index) =>
      check("scope.exact", "failed", { target: { type: "page", number: index + 1 } }),
    );
    open(needsCorrection(many));
    await heading();
    expect(within(table()).getAllByRole("rowheader")).toHaveLength(50);
    fireEvent.click(screen.getByRole("button", { name: "Afficher 10 autres résultats" }));
    const headers = within(table()).getAllByRole("rowheader");
    expect(headers).toHaveLength(60);
    await waitFor(() => expect(document.activeElement).toBe(headers[50]));
    expect(within(headers[50]?.closest("tr") as HTMLElement).getByText("Page 51")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /autres? résultats?$/ })).toBeNull();
  });

  it("rejected: the results read only, links kept, no decision", async () => {
    open(withRun("rejected", usual()));
    await heading();
    expect(tableRules()).toEqual(ORDER);
    expect(liftButtons()).toHaveLength(0);
    expect(screen.queryByText(/peut lever ce doute/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Relancer les contrôles" })).toBeNull();
    expect(within(row("Lisibilité")).getByRole("link", { name: "Aller à la page 2" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Préparer une publication" })).toBeTruthy();
  });

  it("cancelled with results: said no longer used; without results, or before: no section", async () => {
    open(withRun("cancelled", usual()));
    await heading();
    expect(screen.getByText("Demande abandonnée : ces résultats ne servent plus.")).toBeTruthy();
    expect(liftButtons()).toHaveLength(0);
    expect(table()).toBeTruthy();
  });

  it.each([
    ["cancelled", null],
    ["draft", null],
    ["awaiting_authorization", null],
    ["published", checkRun(usual())],
  ])("%s without a section", async (state, run) => {
    open(request({ state, license: "CC-BY-4.0", last_check_run: run }));
    await screen.findByRole("heading", { level: 2, name: "Ce qui sera publié" });
    expect(screen.queryByRole("heading", { level: 2, name: "Contrôles" })).toBeNull();
  });

  it("checking: no table, no progress; the one live region says the checks run", async () => {
    open(
      request({
        state: "checking",
        license: "CC-BY-4.0",
        can: NO_RIGHT,
        last_check_run: checkRun([], { finished_at: null }),
      }),
    );
    await heading();
    expect(status()).toHaveLength(1);
    expect(status()[0]?.textContent).toBe(
      "Les contrôles sont en cours. Les résultats s'afficheront ici.",
    );
    expect(screen.queryByRole("table")).toBeNull();
    const section = (await heading()).closest("section") as HTMLElement;
    expect(section.textContent).not.toMatch(/ sur |terminées/);
    // The header still says it, but is no live region any more.
    const said = screen.getByText("Contrôles en cours, cela peut durer quelques minutes.");
    expect(said.closest("[role='status']")).toBeNull();
    expect(
      screen.getAllByRole("status").filter((region) => /contrôles/i.test(region.textContent ?? "")),
    ).toHaveLength(1);
    await expectAccessible();
  });

  it("checking with a campaign already finished: the state of the request prevails", async () => {
    open(request({ state: "checking", license: "CC-BY-4.0", last_check_run: checkRun(usual()) }));
    await heading();
    expect(status()[0]?.textContent).toMatch(/en cours/);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("authorized without a campaign: the checks are about to start", async () => {
    open(request({ state: "authorized", license: "CC-BY-4.0", last_check_run: null }));
    await heading();
    expect(status()[0]?.textContent).toBe("Les contrôles vont démarrer.");
  });

  it("checking offline: the results will come with the network", async () => {
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    try {
      open(request({ state: "checking", license: "CC-BY-4.0", last_check_run: null }));
      await heading();
      expect(status()[0]?.textContent).toBe(
        "Hors connexion : les résultats s'afficheront au retour du réseau.",
      );
    } finally {
      network(true);
    }
  });

  it("needs correction without a campaign: no result to show", async () => {
    open(needsCorrection([], { last_check_run: null }));
    await heading();
    expect(
      screen.getByText("Aucun résultat de contrôle n'est disponible pour cette demande."),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Relancer les contrôles" })).toBeTruthy();
  });

  it("ready: nothing blocks any more; a warning failed stays visible, not a success", async () => {
    open(withRun("ready", [...passed(), legibility()]));
    await heading();
    expect(screen.getByText("Plus aucune règle bloquante n'empêche la publication.")).toBeTruthy();
    const warning = row("Lisibilité");
    expect(within(warning).getByText("Échec")).toBeTruthy();
    expect(warning.querySelector(".pub-outcome-ok")).toBeNull();
    expect(screen.queryByRole("button", { name: "Relancer les contrôles" })).toBeNull();
  });

  it("ready: the screen follows the request until it is published", async () => {
    let state = "ready";
    open(() => withRun(state, passed()));
    await heading();
    expect(screen.queryByText("Publiée", { exact: true })).toBeNull();
    state = "published";
    // The real delay of the polling (5 s): nothing else makes the screen read again.
    expect(await screen.findByText("Publiée", { exact: true }, { timeout: 8_000 })).toBeTruthy();
  }, 15_000);

  it("targets: the whole scope, a page with or without number, a block, a file, unknown", async () => {
    const targets = [
      { type: "request" },
      { type: "page", number: 2 },
      { type: "page", number: null },
      { type: "block", page_number: 1, block_position: 3 },
      { type: "block", page_number: 1 },
      { type: "file" },
      { type: "zone" },
    ];
    open(needsCorrection(targets.map((target) => check("scope.exact", "failed", { target }))));
    await heading();
    const where = within(table())
      .getAllByRole("row")
      .slice(1)
      .map((line) => within(line).getAllByRole("cell")[2]?.textContent);
    expect(where).toEqual([
      "Tout le périmètre",
      "Page 2",
      "Une page sans numéro",
      "Page 1, bloc 3",
      "Un bloc du périmètre",
      "Un fichier du périmètre",
      "Non précisé",
    ]);
  });

  it("personal data: the types found, in words; an unknown one as « autre donnée personnelle »", async () => {
    const found = (types: string[]) =>
      check("privacy.pii", "failed", { details: { entity_types: types } });
    open(
      needsCorrection([
        found(["PHONE_NUMBER"]),
        found(["EMAIL_ADDRESS", "IBAN_CODE"]),
        found(["X"]),
      ]),
    );
    await heading();
    const lines = within(table()).getAllByRole("row").slice(1);
    const say = (types: string) =>
      `Une donnée personnelle est présente : ${types}. Préparez une nouvelle demande sans ce bloc, ou corrigez par un erratum.`;
    expect(lines.map((line) => line.querySelector(".pub-fix")?.textContent)).toEqual([
      say("numéro de téléphone"),
      say("adresse e-mail, coordonnées bancaires"),
      say("autre donnée personnelle"),
    ]);
  });

  it("messages: specific to a reason, else of the rule, else generic; an unknown rule as « Autre contrôle »", async () => {
    open(
      needsCorrection([
        legibility(),
        check("scope.exact", "uncertain"),
        check("zzz.rule", "failed"),
      ]),
    );
    await heading();
    expect(row("Lisibilité").querySelector(".pub-fix")?.textContent).toBe(
      "Le texte reconnu de cette page est peu lisible. Vérifiez-le ; cet avertissement n'empêche pas la publication.",
    );
    expect(row("Contenu conforme au périmètre").querySelector(".pub-fix")?.textContent).toBe(
      "Le contrôle n'a pas pu trancher. Vérifiez l'élément concerné avant de décider.",
    );
    expect(row("Autre contrôle").querySelector(".pub-fix")?.textContent).toMatch(
      /^Corrigez ce point, ou excluez l'élément concerné\./,
    );
  });

  it("links: to the page when it is known, the consents for a consent, none for an unknown page", async () => {
    open(
      needsCorrection([
        consent(),
        pii(),
        legibility(),
        check("integrity.archived", "failed", { target: { type: "page", number: 9 } }),
      ]),
    );
    await heading();
    const href = (name: string) => within(table()).getByRole("link", { name }).getAttribute("href");
    expect(href("Gérer les consentements de la page 1")).toBe(`/pages/${P1}`);
    expect(href("Aller à la page 2, bloc 2")).toBe(`/pages/${P2}`);
    expect(href("Aller à la page 2")).toBe(`/pages/${P2}`);
    expect(within(row("Pages archivées")).queryAllByRole("link")).toHaveLength(0);
  });

  it("links: to the block itself (`#block-<id>`) when its blocks were read", async () => {
    let state = "draft";
    const can = { update: true, submit: true, cancel: true, authorize: true, recheck: false };
    const selection = { scope: [{ type: "page" as const, page_id: P1, excluded: false }] };
    const fetch = open(
      () =>
        state === "draft"
          ? request({ ...selection, license: "CC-BY-4.0", can })
          : needsCorrection([consent()], selection),
      (req, path) => {
        if (path === `/api/v1/pages/${P1}`) {
          return json({ ...page("a1", "Arrivée au village"), blocks: [block(B1, 1)] });
        }
        if (path.endsWith("/submit")) {
          return json(
            request({
              ...selection,
              state: "awaiting_authorization",
              license: "CC-BY-4.0",
              can: CAN,
            }),
            200,
            { ETag: '"r2"' },
          );
        }
        if (path.endsWith("/authorize")) {
          state = "needs_correction";
          return json({ id: REQ, state: "checking", check_run_id: REQ }, 202);
        }
        return null;
      },
    );
    fireEvent.click((await screen.findAllByRole("button", { name: "Blocs" }))[0] as HTMLElement);
    await screen.findByRole("button", { name: "Blocs (1)" });
    fireEvent.click(screen.getByLabelText("J'ai lu la déclaration et je l'accepte."));
    fireEvent.click(screen.getByRole("button", { name: "Autoriser la publication" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Autoriser" }),
    );
    await heading();
    const link = await within(table()).findByRole("link", {
      name: "Gérer les consentements de la page 1",
    });
    expect(link.getAttribute("href")).toBe(`/pages/${P1}#block-${B1}`);
    expect(calls(fetch, "GET", `/api/v1/pages/${P1}`)).toHaveLength(1);
  });

  it("blocks without a source: said with « Non sourcé »; none: nothing", async () => {
    open(needsCorrection([consent(), ...passed(4)]));
    await heading();
    const note = screen.getByText(/4 blocs sans source seront publiés avec la mention :/);
    expect(within(note).getByText("Non sourcé")).toBeTruthy();
  });

  it("no block without a source: no mention", async () => {
    open(needsCorrection([consent(), ...passed(0)]));
    await heading();
    expect(screen.queryByText(/sans source/)).toBeNull();
  });

  it("canary: no detail outside the allow list, no code, anywhere (dialog and fold open)", async () => {
    const CANARY = "canarie10";
    open(
      needsCorrection([
        pii({
          details: {
            reason: CANARY,
            entity_types: [CANARY, "PHONE_NUMBER"],
            sensitivity: CANARY,
            snippet: CANARY,
            text: CANARY,
            kinds: [CANARY],
            score: 0.123456,
          },
        }),
        check(`${CANARY}.rule`, CANARY, {
          severity: CANARY,
          target: { type: CANARY },
          details: { reason: CANARY },
        }),
        ...passed(),
      ]),
    );
    await heading();
    expect(within(row("Autre contrôle")).getByText("Gravité inconnue")).toBeTruthy();
    expect(within(row("Autre contrôle")).getByText("Résultat inconnu")).toBeTruthy();
    expect(within(row("Autre contrôle")).getByText("Non précisé")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /^Afficher les/ })[0] as HTMLElement);
    fireEvent.click(liftButtons()[0] as HTMLElement);
    await screen.findByRole("alertdialog");
    for (const text of [document.body.textContent ?? "", document.body.innerHTML]) {
      expect(text).not.toContain(CANARY);
      expect(text).not.toContain("0.123456");
    }
    for (const code of ["privacy.pii", "uncertain", "blocking", "PHONE_NUMBER"]) {
      expect(document.body.innerHTML).not.toContain(code);
    }
  });
});

function block(id: string, position: number) {
  return {
    id,
    position,
    type: "text",
    text_content: null,
    text_plain: "Le marché (fictif)",
    file: null,
    caption: null,
    language: "fr",
    trust: {
      status: "documented_fact",
      origin: "human",
      validation_level: "proposed",
      validated_by: null,
      validated_at: null,
    },
    sensitivity: "identifiable_person",
    sacred_archive_requested: false,
    unsourced: true,
    sources: [],
    consents: [],
  };
}

const RECHECK = "/recheck";
const recheckButton = () => screen.findByRole("button", { name: "Relancer les contrôles" });

describe("checks: running them again (E10.5b)", () => {
  it("shown with the right; without it, who may", async () => {
    open(needsCorrection(usual(), { can: NO_RIGHT }));
    await heading();
    expect(screen.queryByRole("button", { name: "Relancer les contrôles" })).toBeNull();
    expect(
      screen.getByText(
        "Relancer les contrôles et lever un doute sont réservés à l'auteur du document et aux administrateurs.",
      ),
    ).toBeTruthy();
  });

  it("sends one POST with its key, announces it, gives the focus to the state", async () => {
    let state = "needs_correction";
    const fetch = open(
      () => (state === "checking" ? request({ state, license: "CC-BY-4.0" }) : needsCorrection()),
      (_req, path) => {
        if (!path.endsWith(RECHECK)) return null;
        state = "checking";
        return json({ id: REQ, state, check_run_id: REQ }, 202);
      },
    );
    fireEvent.click(await recheckButton());
    await waitFor(() => expect(status()[0]?.textContent).toContain("Contrôles relancés."));
    const [sent] = calls(fetch, "POST", RECHECK);
    expect(sent?.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(calls(fetch, "POST", RECHECK)).toHaveLength(1);
    await waitFor(() => expect(document.activeElement?.classList.contains("pub-badge")).toBe(true));
    await waitFor(() => expect(screen.queryByRole("table")).toBeNull());
    expect(status()[0]?.textContent).toContain("Les contrôles sont en cours.");
  });

  it("offline: aria-disabled, nothing sent, then or when the network comes back", async () => {
    const fetch = open(needsCorrection());
    const button = await recheckButton();
    network(false);
    try {
      await waitFor(() => expect(button.getAttribute("aria-disabled")).toBe("true"));
      expect(
        document.getElementById(button.getAttribute("aria-describedby") ?? "")?.textContent,
      ).toMatch(/hors connexion/);
      fireEvent.click(button);
      await settle();
    } finally {
      network(true);
    }
    await settle();
    expect(writes(fetch)).toHaveLength(0);
  });

  it("a lost answer: Réessayer with the same key; after a success, a new key", async () => {
    let posts = 0;
    const fetch = open(needsCorrection(), (_req, path) => {
      if (!path.endsWith(RECHECK)) return null;
      posts += 1;
      if (posts === 1) return problem(503, "UNAVAILABLE");
      return json({ id: REQ, state: "checking", check_run_id: REQ }, 202);
    });
    fireEvent.click(await recheckButton());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(
      "Les contrôles n'ont pas pu être relancés. Vérifiez votre connexion, puis réessayez.",
    );
    await waitFor(() => expect(document.activeElement).toBe(alert));
    fireEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    await waitFor(() => expect(calls(fetch, "POST", RECHECK)).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    // The mock keeps the request in needs_correction: a new gesture, a new key.
    fireEvent.click(await recheckButton());
    await waitFor(() => expect(calls(fetch, "POST", RECHECK)).toHaveLength(3));
    const keys = calls(fetch, "POST", RECHECK).map((r) => r.headers.get("Idempotency-Key"));
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[1]);
  });

  it("offline after a lost answer: Réessayer is aria-disabled, says why, sends nothing", async () => {
    const fetch = open(needsCorrection(), (_req, path) =>
      path.endsWith(RECHECK) ? problem(503, "UNAVAILABLE") : null,
    );
    fireEvent.click(await recheckButton());
    const again = within(await screen.findByRole("alert")).getByRole("button", {
      name: "Réessayer",
    });
    network(false);
    try {
      await waitFor(() => expect(again.getAttribute("aria-disabled")).toBe("true"));
      expect(
        document.getElementById(again.getAttribute("aria-describedby") ?? "")?.textContent,
      ).toMatch(/hors connexion/);
      fireEvent.click(again);
      await settle();
    } finally {
      network(true);
    }
    await settle();
    expect(calls(fetch, "POST", RECHECK)).toHaveLength(1);
  });

  it("« Contrôles relancés » is not said again when the results come", async () => {
    let state = "needs_correction";
    open(
      () => (state === "checking" ? request({ state, license: "CC-BY-4.0" }) : needsCorrection()),
      (_req, path) => {
        if (!path.endsWith(RECHECK)) return null;
        state = "checking";
        return json({ id: REQ, state, check_run_id: REQ }, 202);
      },
    );
    fireEvent.click(await recheckButton());
    await waitFor(() => expect(status()[0]?.textContent).toContain("Contrôles relancés."));
    await waitFor(() => expect(screen.queryByRole("table")).toBeNull());
    state = "needs_correction";
    // The page comes back to the foreground: the request is read again (as the polling does).
    act(() => {
      window.dispatchEvent(new Event("visibilitychange"));
    });
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    expect(status()[0]?.textContent).toBe("");
  });

  it("409 transition: said, the request read again, no Réessayer", async () => {
    const fetch = open(needsCorrection(), (_req, path) =>
      path.endsWith(RECHECK) ? problem(409, "PUBLICATION_INVALID_TRANSITION") : null,
    );
    const button = await recheckButton();
    const before = reads(fetch);
    fireEvent.click(button);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Cette demande a changé d'état. Voici son état actuel.");
    expect(within(alert).queryByRole("button")).toBeNull();
    await waitFor(() => expect(reads(fetch)).toBeGreaterThan(before));
  });

  it("403 MFA_REQUIRED: nothing in the section, the focus on the banner", async () => {
    open(needsCorrection(), (_req, path) =>
      path.endsWith(RECHECK) ? problem(403, "MFA_REQUIRED") : null,
    );
    fireEvent.click(await recheckButton());
    await waitFor(() =>
      expect(document.activeElement?.textContent).toBe("Se reconnecter avec un second facteur"),
    );
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.queryByText(/n'ont pas pu être relancés/)).toBeNull();
  });
});

const OVERRIDE = "/override";
const REASON = "Le numéro est celui de la mairie, public (fictif).";

/** Opens the dialog from the table; gives back the opener and the reason field. */
async function openDialog() {
  await heading();
  const opener = liftButtons()[0] as HTMLElement;
  fireEvent.click(opener);
  const dialog = await screen.findByRole("alertdialog", {
    name: "Lever le doute · Données personnelles, Page 2, bloc 2",
  });
  const field = within(dialog).getByLabelText(/^Raison/) as HTMLTextAreaElement;
  return { opener, dialog: within(dialog), field };
}
const submit = (dialog: ReturnType<typeof within>) =>
  fireEvent.click(dialog.getByRole("button", { name: "Lever le doute" }));

describe("checks: lifting a doubt (E10.5b)", () => {
  it("a reason too short: said under the field, nothing sent", async () => {
    const fetch = open(needsCorrection());
    const { dialog, field } = await openDialog();
    await waitFor(() => expect(document.activeElement).toBe(field));
    expect(field.maxLength).toBe(1000);
    fireEvent.change(field, { target: { value: "court" } });
    submit(dialog);
    expect(dialog.getByText("La raison doit compter de 10 à 1 000 caractères.")).toBeTruthy();
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(field);
    expect(writes(fetch)).toHaveLength(0);
  });

  it.each([
    ["ready", "Doute levé. Plus rien ne bloque : la demande est prête."],
    ["needs_correction", "Doute levé. D'autres points restent à corriger."],
  ])("lifted, the request %s: announced, the focus on « Contrôles »", async (after, said) => {
    let lifted = false;
    const fetch = open(
      () =>
        lifted
          ? withRun(after, usual({ overridden: true, overridable: false }))
          : needsCorrection(),
      (req, path) => {
        if (!path.endsWith(OVERRIDE)) return null;
        lifted = true;
        return json({
          id: "0193a000-0000-7000-8000-0000000000f1",
          overridden: true,
          overridden_by: "0193a000-0000-7000-8000-0000000000ff",
          overridden_at: "2026-12-20T10:00:00Z",
          reason: REASON,
          request_id: REQ,
          request_state: after,
        });
      },
    );
    const { dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: `  ${REASON} ` } });
    submit(dialog);
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    const [sent] = calls(fetch, "POST", OVERRIDE);
    expect(await sent?.clone().json()).toEqual({ reason: REASON });
    expect(sent?.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    await waitFor(() => expect(status()[0]?.textContent).toContain(said));
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { level: 2, name: "Contrôles" }),
      ),
    );
    await waitFor(() =>
      expect(within(row("Données personnelles")).getByText("Doute levé")).toBeTruthy(),
    );
  });

  it("422 on the reason: said under the field, the dialog open, the input kept, no reread", async () => {
    const fetch = open(needsCorrection(), (_req, path) =>
      path.endsWith(OVERRIDE)
        ? problem(422, "VALIDATION_ERROR", { errors: [{ field: "reason", code: "LENGTH" }] })
        : null,
    );
    const { dialog, field } = await openDialog();
    const before = reads(fetch);
    fireEvent.change(field, { target: { value: REASON } });
    submit(dialog);
    expect(
      await dialog.findByText("La raison doit compter de 10 à 1 000 caractères."),
    ).toBeTruthy();
    expect(screen.getByRole("alertdialog")).toBeTruthy();
    expect(field.value).toBe(REASON);
    expect(field.getAttribute("aria-invalid")).toBe("true");
    // Perf 7: a refusal of the field leaves the results as they are, unread.
    await settle();
    expect(reads(fetch)).toBe(before);
  });

  it("while sending: neither Échap nor « Revenir » close the dialog; the refusal is said in it", async () => {
    const fetch = open(needsCorrection());
    const answer = fetch.getMockImplementation();
    let release: (response: Response) => void = () => undefined;
    fetch.mockImplementation((r: Request) =>
      r.method === "POST"
        ? new Promise<Response>((resolve) => {
            release = resolve;
          })
        : (answer?.(r) as Promise<Response>),
    );
    const { dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: REASON } });
    submit(dialog);
    await waitFor(() => expect(calls(fetch, "POST", OVERRIDE)).toHaveLength(1));
    const back = dialog.getByRole("button", { name: "Revenir" });
    await waitFor(() => expect(back.getAttribute("aria-disabled")).toBe("true"));
    expect(field.readOnly).toBe(true);
    fireEvent.keyDown(field, { key: "Escape" });
    fireEvent.click(back);
    await settle();
    expect(screen.getByRole("alertdialog")).toBeTruthy();
    await act(async () => {
      release(problem(503, "UNAVAILABLE"));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect((await dialog.findByRole("alert")).textContent).toContain("L'action n'a pas abouti.");
    expect(back.getAttribute("aria-disabled")).toBe("false");
  });

  it("offline after a lost answer: Réessayer is aria-disabled, says why, sends nothing", async () => {
    const fetch = open(needsCorrection(), (_req, path) => {
      if (path.endsWith(OVERRIDE)) throw new TypeError("Failed to fetch");
      return null;
    });
    const { dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: REASON } });
    submit(dialog);
    const again = within(await dialog.findByRole("alert")).getByRole("button", {
      name: "Réessayer",
    });
    network(false);
    try {
      await waitFor(() => expect(again.getAttribute("aria-disabled")).toBe("true"));
      expect(
        document.getElementById(again.getAttribute("aria-describedby") ?? "")?.textContent,
      ).toMatch(/hors connexion/);
      fireEvent.click(again);
      await settle();
      expect(calls(fetch, "POST", OVERRIDE)).toHaveLength(1);
    } finally {
      network(true);
    }
  });

  it.each([
    ["already_lifted", "Ce doute a déjà été levé. Voici les résultats à jour."],
    ["not_latest_run", "Les contrôles ont été relancés depuis. Voici les nouveaux résultats."],
    [
      "not_uncertain",
      "Ce résultat n'est pas un doute : il ne peut pas être levé. Voici les résultats à jour.",
    ],
    ["not_blocking", "Ce résultat n'est pas bloquant : il n'a pas à être levé."],
    ["something_else", "Ce doute ne peut pas être levé. Voici les résultats à jour."],
  ])(
    "409 CHECK_NOT_OVERRIDABLE %s: said in the section, the results read again",
    async (reason, said) => {
      const fetch = open(needsCorrection(), (_req, path) =>
        path.endsWith(OVERRIDE) ? problem(409, "CHECK_NOT_OVERRIDABLE", { reason }) : null,
      );
      const { dialog, field } = await openDialog();
      const before = reads(fetch);
      fireEvent.change(field, { target: { value: REASON } });
      submit(dialog);
      await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toBe(said);
      await waitFor(() => expect(document.activeElement).toBe(alert));
      await waitFor(() => expect(reads(fetch)).toBeGreaterThan(before));
    },
  );

  it.each([
    [
      409,
      "PUBLICATION_INVALID_TRANSITION",
      "Cette demande a changé d'état. Voici son état actuel.",
    ],
    [404, "NOT_FOUND", "Ce résultat est introuvable. Voici les résultats à jour."],
  ])("%i %s: said in the section, the dialog closed", async (code, name, said) => {
    open(needsCorrection(), (_req, path) => (path.endsWith(OVERRIDE) ? problem(code, name) : null));
    const { dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: REASON } });
    submit(dialog);
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect((await screen.findByRole("alert")).textContent).toBe(said);
  });

  it("403 without the right: said in the dialog, no Réessayer", async () => {
    open(needsCorrection(), (_req, path) =>
      path.endsWith(OVERRIDE) ? problem(403, "FORBIDDEN_ACTION") : null,
    );
    const { dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: REASON } });
    submit(dialog);
    const alert = await dialog.findByRole("alert");
    expect(alert.textContent).toBe(
      "Seul l'auteur du document ou un administrateur peut lever ce doute.",
    );
    expect(within(alert).queryByRole("button")).toBeNull();
  });

  it("a lost answer: Réessayer with the same key and reason; a reason changed, a new key", async () => {
    const fetch = open(needsCorrection(), (_req, path) => {
      if (path.endsWith(OVERRIDE)) throw new TypeError("Failed to fetch");
      return null;
    });
    const { dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: REASON } });
    submit(dialog);
    const alert = await dialog.findByRole("alert");
    expect(alert.textContent).toContain("L'action n'a pas abouti.");
    fireEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    await waitFor(() => expect(calls(fetch, "POST", OVERRIDE)).toHaveLength(2));
    expect(field.value).toBe(REASON);
    await dialog.findByRole("alert");
    fireEvent.change(field, { target: { value: `${REASON} Vérifié.` } });
    submit(dialog);
    await waitFor(() => expect(calls(fetch, "POST", OVERRIDE)).toHaveLength(3));
    const keys = calls(fetch, "POST", OVERRIDE).map((r) => r.headers.get("Idempotency-Key"));
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[1]);
  });

  it("offline: the decision cannot be confirmed; Échap and Revenir give the focus back", async () => {
    const fetch = open(needsCorrection());
    const { opener, dialog, field } = await openDialog();
    fireEvent.change(field, { target: { value: REASON } });
    network(false);
    try {
      const confirm = dialog.getByRole("button", { name: "Lever le doute" });
      await waitFor(() => expect(confirm.getAttribute("aria-disabled")).toBe("true"));
      expect(
        document.getElementById(confirm.getAttribute("aria-describedby") ?? "")?.textContent,
      ).toMatch(/hors connexion/);
      fireEvent.click(confirm);
      await settle();
      fireEvent.keyDown(document.activeElement as HTMLElement, { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
      await waitFor(() => expect(document.activeElement).toBe(opener));
      // The decision itself cannot be opened offline.
      expect(opener.getAttribute("aria-disabled")).toBe("true");
    } finally {
      network(true);
    }
    await settle();
    expect(writes(fetch)).toHaveLength(0);

    const again = await openDialog();
    fireEvent.click(again.dialog.getByRole("button", { name: "Revenir" }));
    await waitFor(() => expect(document.activeElement).toBe(again.opener));
  });

  it("axe: needs correction, and the dialog open", async () => {
    open(needsCorrection());
    await heading();
    await expectAccessible();
    await openDialog();
    await expectAccessible();
  });
});

describe("page editor: a link to a block (E10.5b)", () => {
  it("`#block-<id>`: the block takes the focus once the blocks are drawn", async () => {
    const A = page("a1", "Le marché");
    const B2 = "0193a000-0000-7000-8000-0000000000b2";
    serve(
      documentsApi((req) => {
        const path = new URL(req.url).pathname;
        if (path !== `/api/v1/pages/${A.id}`) return null;
        return json({ ...A, can: { edit: false }, blocks: [block(B1, 1), block(B2, 2)] }, 200, {
          ETag: '"v1"',
        });
      }),
    );
    const path = `/pages/${A.id}#block-${B2}`;
    window.history.replaceState(null, "", path);
    renderApp(fakeClient(signedIn()), path);
    await screen.findByRole("heading", { name: "Blocs de la page" });
    await waitFor(() => expect(document.activeElement?.id).toBe(`block-${B2}`));
  });

  it("reached by a change of screen, the page already read: the block wins over the screen", async () => {
    const A = page("a1", "Le marché");
    const B2 = "0193a000-0000-7000-8000-0000000000b2";
    serve(
      documentsApi((req) => {
        const path = new URL(req.url).pathname;
        if (path !== `/api/v1/pages/${A.id}`) return null;
        return json({ ...A, can: { edit: false }, blocks: [block(B1, 1), block(B2, 2)] }, 200, {
          ETag: '"v1"',
        });
      }),
    );
    const editor = `/pages/${A.id}`;
    window.history.replaceState(null, "", editor);
    renderApp(fakeClient(signedIn()), editor);
    await screen.findByRole("heading", { name: "Blocs de la page" });
    go(`/documents/${DOC}`);
    await screen.findByRole("heading", { level: 1, name: "Mouyondzi" });
    // Back to the page, in the cache: drawn in the same commit as the change of screen.
    go(`${editor}#block-${B2}`);
    await waitFor(() => expect(document.activeElement?.id).toBe(`block-${B2}`));
    await settle();
    expect(document.activeElement?.id).toBe(`block-${B2}`);
  });
});

/** A change of address made by the browser (history), as a link of the router does it. */
function go(path: string) {
  act(() => {
    window.history.pushState(null, "", path);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}
