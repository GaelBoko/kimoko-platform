// E12.5c: suspending and resuming a publication from "Sur le portail". What the three actions
// share (length of the reason, lists read again after a refusal) is in publicationWithdraw.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { problem } from "../importsFixtures";
import { expectAccessible, hold, json, resetBetweenTests, setNetwork } from "../support";
import { REQ } from "./fixtures";
import {
  event,
  facts,
  NONE,
  open,
  portal,
  PUB,
  type Publication,
  publication,
  SCREEN,
  URL_PUBLIC,
  type World,
} from "./portalWorld";

resetBetweenTests();
afterEach(() => setNetwork(true));

const SUSPEND = "Suspendre la publication";
const RESUME = "Reprendre la publication";
const WITHDRAW = "Retirer la publication";
const OPTIONS = "Modifier les options";
const WHY = "Vérification demandée par la famille.";
const AGAIN = "Second signalement, reçu par courrier.";
const LOST = /^L'action n'a pas abouti\. Vérifiez votre connexion, puis réessayez/;
const BY_ADMIN = /Seul un administrateur peut la reprendre\./;
const SUSPENDED = /^Publication suspendue\. La copie publique est en cours de suppression/;
const RESUMED = /^Publication reprise\. La copie publique est en cours de remise/;

const ADMIN = { update: true, withdraw: true };
const live = () => publication({ can: { ...ADMIN, suspend: true, resume: false } });
const paused = () =>
  publication({ state: "suspended", can: { ...ADMIN, suspend: false, resume: true } });

/** The API as an administrator, not the author, sees it: each action changes the publication. */
function world(
  start: Publication = live(),
  refuse: (action: string) => Response | null = () => null,
  more: World = {},
) {
  const publications = [start];
  const history =
    start.state === "suspended" ? [event("SUSPENDED", "20", { reason: "Ancien motif." })] : [];
  const reasons = [WHY, AGAIN];
  const to = (state: string) => {
    publications[0] = state === "suspended" ? paused() : live();
    history.push(
      state === "suspended"
        ? event("SUSPENDED", String(26 + history.length), { reason: reasons.shift() ?? "" })
        : event("RESUMED", String(26 + history.length)),
    );
  };
  const fetch = open(SCREEN, {
    author: false,
    history,
    ...more,
    publications,
    answer: (path, url) => {
      const action = /\/(suspend|resume)$/.exec(path)?.[1];
      if (action === undefined) return more.answer?.(path, url) ?? null;
      const refused = refuse(action);
      if (refused !== null) return refused;
      const state = action === "suspend" ? "suspended" : "published";
      to(state);
      return json({ id: PUB, request_id: REQ, state, ended_at: null }, 202);
    },
  });
  const sent = () => fetch.mock.calls.map(([r]) => r).filter((r) => r.method === "POST");
  const keys = () => sent().map((r) => r.headers.get("Idempotency-Key"));
  return { fetch, sent, keys, to };
}

const button = async (name: string) => (await portal()).findByRole("button", { name });
const names = async () =>
  (await portal()).queryAllByRole("button").map((element) => element.textContent);

async function openDialog(name: string, reason = "") {
  const opener = await button(name);
  opener.focus();
  fireEvent.click(opener);
  const element = await screen.findByRole("alertdialog", { name: `${name} ?` });
  const dialog = within(element);
  if (reason !== "")
    fireEvent.change(dialog.getByLabelText(/^Motif/), { target: { value: reason } });
  const confirm = () => dialog.getByRole("button", { name });
  return { opener, element, dialog, confirm };
}
const closed = () => waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));
/** Every read waits until told. */
function slowReads(fetch: ReturnType<typeof open>) {
  const answer = fetch.getMockImplementation();
  let release: () => void = () => undefined;
  const gate = new Promise<void>((resolve) => (release = resolve));
  fetch.mockImplementation(async (request: Request) => {
    if (request.method === "GET") await gate;
    return (await answer?.(request)) as Response;
  });
  return () => release();
}
async function doIt(name: string, reason = "") {
  const { confirm } = await openDialog(name, reason);
  fireEvent.click(confirm());
  await closed();
}

describe("suspending and resuming: who (E12.5c)", () => {
  it("administrator, published: the portal first, then suspend and withdraw", async () => {
    world();
    expect((await button(SUSPEND)).className).not.toContain("primary");
    expect(await names()).toEqual([OPTIONS, SUSPEND, WITHDRAW]);
    const link = (await portal()).getByRole("link", { name: /Voir sur le portail/ });
    const after = link.compareDocumentPosition(await button(SUSPEND));
    expect(after & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("administrator, suspended: resuming is the main action", async () => {
    world(paused());
    const resume = await button(RESUME);
    expect(await names()).toEqual([RESUME, OPTIONS, WITHDRAW]);
    expect(resume.className).not.toBe((await button(WITHDRAW)).className);
    expect(screen.queryByText(BY_ADMIN)).toBeNull();
  });

  it.each([
    ["author", true],
    ["archivist", false],
  ])("%s, published: neither", async (_name, author) => {
    world(publication({ can: { ...NONE, ...ADMIN } }), undefined, { author });
    await button(WITHDRAW);
    expect(await names()).toEqual([OPTIONS, WITHDRAW]);
  });

  it.each([
    ["author", true],
    ["archivist", false],
  ])("%s, suspended: told who may resume", async (_name, author) => {
    world(publication({ state: "suspended", can: { ...NONE, ...ADMIN } }), undefined, { author });
    await button(WITHDRAW);
    expect(await names()).toEqual([OPTIONS, WITHDRAW]);
    expect(await screen.findByText(BY_ADMIN)).toBeTruthy();
  });
});

describe("suspending and resuming: the dialogs (E12.5c)", () => {
  it("suspending: its consequences, the author may read the reason; no axe violation", async () => {
    const { sent } = world();
    const { dialog, confirm } = await openDialog(SUSPEND);
    expect(dialog.getAllByRole("listitem")).toHaveLength(3);
    expect(
      dialog.getByText(/L'auteur du document pourra lire ce motif, jamais le public/),
    ).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(dialog.getByLabelText(/^Motif/)));
    await expectAccessible();
    fireEvent.click(confirm());
    expect(dialog.getByText("Le motif doit compter de 10 à 1 000 caractères.")).toBeTruthy();
    await settle();
    expect(sent()).toHaveLength(0);
  });

  it("resuming: no reason, the focus on « Revenir »; given up, back on the button", async () => {
    const { sent } = world(paused());
    const { opener, dialog } = await openDialog(RESUME);
    expect(dialog.getAllByRole("listitem")).toHaveLength(3);
    expect(dialog.queryByRole("textbox")).toBeNull();
    const back = dialog.getByRole("button", { name: "Revenir" });
    await waitFor(() => expect(document.activeElement).toBe(back));
    await expectAccessible();
    fireEvent.click(back);
    await closed();
    await waitFor(() => expect(document.activeElement).toBe(opener));
    expect(sent()).toHaveLength(0);
  });
});

describe("suspending and resuming: the answer (E12.5c)", () => {
  it("suspended: said, with its date and reason, the focus on the section, resuming offered", async () => {
    const log = vi.spyOn(console, "error");
    const { sent } = world();
    const { confirm } = await openDialog(SUSPEND, ` ${WHY} `);
    // A double click sends once.
    fireEvent.click(confirm());
    fireEvent.click(confirm());
    await closed();
    expect((await screen.findByText(SUSPENDED)).closest("[role='status']")).toBeTruthy();
    const section = await portal();
    expect(document.activeElement).toBe(section.getByRole("heading", { name: "Sur le portail" }));
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", WHY));
    expect((await facts())["Suspendue le"]).toBe("26 décembre 2026");
    expect(section.queryByRole("link", { name: /Voir sur le portail/ })).toBeNull();
    expect(await button(RESUME)).toBeTruthy();
    expect(sent()).toHaveLength(1);
    expect(sent()[0]?.url).toMatch(new RegExp(`/publications/${PUB}/suspend$`));
    expect(await sent()[0]?.clone().json()).toEqual({ reason: WHY });
    expect(JSON.stringify([{ ...localStorage }, { ...sessionStorage }])).not.toContain(WHY);
    expect(JSON.stringify(log.mock.calls)).not.toContain(WHY);
    expect(window.location.href).not.toContain("famille");
    await expectAccessible();
  });

  it("suspended, the reads slow: the new state at once; not told that only another may resume", async () => {
    const { fetch } = world();
    const { confirm } = await openDialog(SUSPEND, WHY);
    hold(fetch, "GET");
    fireEvent.click(confirm());
    await closed();
    const section = await portal();
    expect(section.getByText("Suspendue", { exact: true })).toBeTruthy();
    expect(screen.queryByText("Publiée", { exact: true })).toBeNull();
    expect(screen.queryByText(BY_ADMIN)).toBeNull();
    expect(await names()).toEqual([]);
    // Its request stays below: the right to read it does not change.
    expect(screen.getByRole("heading", { name: "Ce qui sera publié" })).toBeTruthy();
    expect(section.queryByRole("link", { name: /Voir sur le portail/ })).toBeNull();
  });

  it("resumed: no body, the date and the reason gone, the link only with the address read", async () => {
    const { fetch, sent } = world(paused());
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", "Ancien motif."));
    const { confirm } = await openDialog(RESUME);
    const release = slowReads(fetch);
    fireEvent.click(confirm());
    await closed();
    expect((await screen.findByText(RESUMED)).closest("[role='status']")).toBeTruthy();
    expect(screen.queryByText(SUSPENDED)).toBeNull();
    expect(await facts()).not.toHaveProperty("Motif");
    expect(await facts()).not.toHaveProperty("Suspendue le");
    const section = await portal();
    expect(section.getByText("Publiée", { exact: true })).toBeTruthy();
    expect(section.queryByRole("link", { name: /Voir sur le portail/ })).toBeNull();
    expect(document.activeElement).toBe(section.getByRole("heading", { name: "Sur le portail" }));
    expect(await sent()[0]?.clone().text()).toBe("");
    expect(sent()[0]?.headers.get("Idempotency-Key")).toBeTruthy();
    release();
    const link = await section.findByRole("link", { name: /Voir sur le portail/ });
    expect(link.getAttribute("href")).toBe(URL_PUBLIC);
  });

  it("suspended, resumed, suspended again: the last reason, never the first meanwhile", async () => {
    const { fetch, keys } = world();
    await doIt(SUSPEND, WHY);
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", WHY));
    await doIt(RESUME);
    const { confirm } = await openDialog(SUSPEND, AGAIN);
    const release = slowReads(fetch);
    fireEvent.click(confirm());
    await closed();
    await screen.findByText(SUSPENDED);
    await settle();
    expect(screen.queryByText(WHY)).toBeNull();
    expect(await facts()).not.toHaveProperty("Suspendue le");
    release();
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", AGAIN));
    expect((await facts())["Suspendue le"]).toBe("28 décembre 2026");
    expect(new Set(keys()).size).toBe(3);
  });
});

describe("suspending and resuming: refused (E12.5c)", () => {
  it.each([
    [SUSPEND, WHY, live],
    [RESUME, "", paused],
  ])("%s, lost, tried again: the same key", async (name, reason, start) => {
    let down = true;
    const { keys, sent } = world(start(), () => (down ? problem(503, "DOWN") : null));
    const { dialog, confirm } = await openDialog(name, reason);
    fireEvent.click(confirm());
    const lost = await dialog.findByText(LOST);
    // Nothing was typed to resume: nothing is said to be kept.
    expect(/saisie/.test(lost.textContent ?? "")).toBe(reason !== "");
    await expectAccessible();
    down = false;
    fireEvent.click(dialog.getByRole("button", { name: "Réessayer" }));
    await closed();
    expect(sent()).toHaveLength(2);
    expect(keys()[0]).toBeTruthy();
    expect(keys()[1]).toBe(keys()[0]);
  });

  it("422 on the reason: said under it", async () => {
    world(live(), () =>
      problem(422, "VALIDATION_ERROR", { errors: [{ field: "reason", code: "LENGTH" }] }),
    );
    const { dialog, confirm } = await openDialog(SUSPEND, WHY);
    fireEvent.click(confirm());
    expect(await dialog.findByText("Le motif doit compter de 10 à 1 000 caractères.")).toBeTruthy();
  });

  it.each([
    [SUSPEND, WHY, live, "suspended", "Suspendue"],
    [RESUME, "", paused, "published", "Publiée"],
  ])(
    "%s, 409: already done elsewhere, the state read again",
    async (name, reason, start, state, badge) => {
      const { to } = world(start(), () => {
        to(state);
        return problem(409, "PUBLICATION_INVALID_TRANSITION");
      });
      await doIt(name, reason);
      const alert = await screen.findByRole("alert");
      await waitFor(() =>
        expect(alert.textContent).toBe(
          "Cette publication a changé d'état entre-temps. Votre action n'a pas été faite. Voici son état actuel.",
        ),
      );
      expect((await portal()).getByText(badge, { exact: true })).toBeTruthy();
      expect(screen.queryByText(SUSPENDED)).toBeNull();
      expect(screen.queryByText(RESUMED)).toBeNull();
    },
  );

  it.each([
    [SUSPEND, WHY, live],
    [RESUME, "", paused],
  ])("%s, 404: nothing left of the publication", async (name, reason, start) => {
    world(start(), () => problem(404, "NOT_FOUND"));
    await doIt(name, reason);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/^Cette publication est introuvable\./);
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect(screen.queryByText("Carnets du marché")).toBeNull();
    expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("403 MFA_REQUIRED on a resumption: the second-factor banner takes over", async () => {
    world(paused(), () => problem(403, "MFA_REQUIRED"));
    await doIt(RESUME);
    const banner = await screen.findByRole("button", {
      name: "Se reconnecter avec un second facteur",
    });
    await waitFor(() => expect(document.activeElement).toBe(banner));
  });
});

describe("suspending and resuming: without the network (E12.5c)", () => {
  it.each([
    [SUSPEND, live],
    [RESUME, paused],
  ])("%s: there, inactive, and says why", async (name, start) => {
    world(start());
    const opener = await button(name);
    setNetwork(false);
    await waitFor(() => expect(opener.getAttribute("aria-disabled")).toBe("true"));
    const why = document.getElementById(opener.getAttribute("aria-describedby") ?? "");
    expect(why?.textContent).toContain("Vous êtes hors connexion.");
    fireEvent.click(opener);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it.each([
    [SUSPEND, WHY, live, /ne peut pas être suspendue sans réseau/],
    [RESUME, "", paused, /ne peut pas être reprise sans réseau/],
  ])("%s, cut while open: nothing sent, then or later", async (name, reason, start, said) => {
    const { sent } = world(start());
    const { dialog, confirm } = await openDialog(name, reason);
    setNetwork(false);
    expect(await dialog.findByText(said)).toBeTruthy();
    fireEvent.click(confirm());
    await settle();
    setNetwork(true);
    await settle();
    expect(sent()).toHaveLength(0);
  });
});

describe("suspending and resuming: changed elsewhere, or not told (E12.5c, QA)", () => {
  /** The network comes back: the state is read again. */
  async function readAgain(badge: string) {
    setNetwork(false);
    await settle();
    setNetwork(true);
    await waitFor(async () =>
      expect((await portal()).getByText(badge, { exact: true })).toBeTruthy(),
    );
  }

  it("resumed then suspended elsewhere, the history unread: never the first reason", async () => {
    let down = false;
    const { to } = world(paused(), undefined, {
      answer: (path) => (down && path.endsWith("/history") ? problem(400, "DOWN") : null),
    });
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", "Ancien motif."));
    to("published");
    await readAgain("Publiée");
    down = true;
    to("suspended");
    await readAgain("Suspendue");
    expect(await facts()).not.toHaveProperty("Motif");
    expect(await facts()).not.toHaveProperty("Suspendue le");
  });

  it.each([
    [SUSPEND, WHY, live, "suspended", "Suspendue"],
    [RESUME, "", paused, "published", "Publiée"],
  ])("%s, done but the answer lost, given up: the state is read", async (...given) => {
    const [name, reason, start, state, badge] = given;
    const { to } = world(start(), () => {
      to(state);
      return problem(503, "DOWN");
    });
    const { dialog, confirm } = await openDialog(name, reason);
    fireEvent.click(confirm());
    await dialog.findByText(LOST);
    fireEvent.click(dialog.getByRole("button", { name: "Revenir" }));
    await closed();
    await waitFor(async () =>
      expect((await portal()).getByText(badge, { exact: true })).toBeTruthy(),
    );
    // Its button went with the state it was offered for.
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sur le portail" })),
    );
  });

  it("suspended elsewhere: the focus on the button that goes is given to the section", async () => {
    const { to } = world();
    (await button(SUSPEND)).focus();
    to("suspended");
    await readAgain("Suspendue");
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sur le portail" }));
  });

  it.each([
    [SUSPEND, WHY, live],
    [RESUME, "", paused],
  ])("%s, 403: the right is missing, not the publication", async (name, reason, start) => {
    world(start(), () => problem(403, "FORBIDDEN_ACTION"));
    const { dialog, confirm } = await openDialog(name, reason);
    fireEvent.click(confirm());
    expect(
      await dialog.findByText(
        "Vous n'avez pas le droit de faire cette action sur cette publication.",
      ),
    ).toBeTruthy();
    expect(dialog.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });
});
