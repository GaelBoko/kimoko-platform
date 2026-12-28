// E12.5b: withdrawing a publication from "Sur le portail".
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { problem } from "../importsFixtures";
import { expectAccessible, hold, json, resetBetweenTests, setNetwork } from "../support";
import { P2, REQ, request } from "./fixtures";
import {
  event,
  facts,
  NONE,
  open,
  portal,
  PUB,
  type Publication,
  publication,
  reads,
  SCREEN,
  withdrawn,
  type World,
} from "./portalWorld";

resetBetweenTests();
afterEach(() => setNetwork(true));

const WHY = "Un témoin a demandé le retrait de ses propos.";
const LENGTH = "Le motif doit compter de 10 à 1 000 caractères.";
const LOST =
  "L'action n'a pas abouti. Vérifiez votre connexion, puis réessayez : votre saisie est conservée.";
const ACTION = "Retirer la publication";

/** The API with a withdrawal: `refuse` answers instead of it, while it gives something. */
function world(refuse: () => Response | null = () => null, more: World = {}) {
  const publications: Publication[] = more.publications ?? [publication()];
  const history: ReturnType<typeof event>[] = [];
  const end = (reason: string) => {
    publications[0] = withdrawn();
    history.push(event("WITHDRAWN", "28", { reason }));
  };
  const fetch = open(SCREEN, {
    history,
    ...more,
    publications,
    answer: (path, url) => {
      if (!path.endsWith("/withdraw")) return more.answer?.(path, url) ?? null;
      const refused = refuse();
      if (refused !== null) return refused;
      end(WHY);
      const ended_at = "2026-12-28T10:00:00Z";
      return json({ id: PUB, request_id: REQ, state: "withdrawn", ended_at }, 202);
    },
  });
  const sent = () => fetch.mock.calls.map(([r]) => r).filter((r) => r.method === "POST");
  const keys = () => sent().map((r) => r.headers.get("Idempotency-Key"));
  return { fetch, sent, keys, end };
}

const opener = async () => (await portal()).findByRole("button", { name: ACTION });

async function openDialog(reason = "") {
  const button = await opener();
  button.focus();
  fireEvent.click(button);
  const element = await screen.findByRole("alertdialog", { name: "Retirer la publication ?" });
  const dialog = within(element);
  const field = dialog.getByLabelText<HTMLTextAreaElement>(/^Motif/);
  if (reason !== "") fireEvent.change(field, { target: { value: reason } });
  const confirm = () => dialog.getByRole("button", { name: ACTION });
  return { button, element, dialog, field, confirm };
}
const closed = () => waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

describe("withdrawing: who, and the dialog (E12.5b)", () => {
  it("offered by `can.withdraw` alone, suspended too; the link to the portal stays the main action", async () => {
    world(undefined, {
      author: false,
      publications: [publication({ state: "suspended", can: { ...NONE, withdraw: true } })],
    });
    expect(await opener()).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Suspendre|Reprendre|Modifier/ })).toBeNull();
  });

  it("a reader who may not: no button", async () => {
    world(undefined, { author: false, publications: [publication({ can: NONE })] });
    await facts();
    expect(screen.queryByRole("button", { name: ACTION })).toBeNull();
  });

  it("says four consequences, takes the reason, has no axe violation", async () => {
    world();
    const { element, dialog, field } = await openDialog();
    expect(dialog.getAllByRole("listitem")).toHaveLength(4);
    const body = document.getElementById(element.getAttribute("aria-describedby") ?? "");
    expect(body?.textContent).toContain("Le retrait est définitif.");
    await waitFor(() => expect(document.activeElement).toBe(field));
    expect(field.maxLength).toBe(1000);
    await expectAccessible();
  });

  it.each([
    ["empty", ""],
    ["9 characters", "a".repeat(9)],
    ["9 characters of two units", "🐘".repeat(9)],
    ["spaces", " ".repeat(20)],
    ["3 characters among spaces", `${" ".repeat(10)}abc${" ".repeat(10)}`],
    ["1001 characters", "a".repeat(1001)],
  ])("%s: said under the field, which takes the focus; nothing sent", async (_name, reason) => {
    const { sent } = world();
    const { field, confirm, dialog } = await openDialog(reason);
    confirm().focus();
    fireEvent.click(confirm());
    expect(dialog.getByText(LENGTH)).toBeTruthy();
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(field);
    await settle();
    expect(sent()).toHaveLength(0);
  });

  it.each([
    ["10", "a".repeat(10)],
    ["1000", "a".repeat(1000)],
  ])("%s characters are sent, trimmed", async (_name, reason) => {
    const { sent } = world();
    const { confirm } = await openDialog(` ${reason} `);
    fireEvent.click(confirm());
    await closed();
    expect(await sent()[0]?.clone().json()).toEqual({ reason });
  });

  it("given up: nothing sent, the focus back on the button, an empty reason next time", async () => {
    const { sent } = world();
    const { button, dialog } = await openDialog("Erreur");
    fireEvent.click(dialog.getByRole("button", { name: ACTION }));
    fireEvent.click(dialog.getByRole("button", { name: "Revenir" }));
    await closed();
    await waitFor(() => expect(document.activeElement).toBe(button));
    const again = await openDialog();
    expect(again.field.value).toBe("");
    expect(again.dialog.queryByText(LENGTH)).toBeNull();
    fireEvent.keyDown(again.field, { key: "Escape" });
    await closed();
    expect(sent()).toHaveLength(0);
  });
});

describe("withdrawing: the answer (E12.5b)", () => {
  it("withdrawn: said, shown with its reason, the focus on the section, a new request offered", async () => {
    const log = vi.spyOn(console, "error");
    const { sent } = world();
    const { confirm } = await openDialog(WHY);
    // A double click sends once.
    fireEvent.click(confirm());
    fireEvent.click(confirm());
    await closed();
    const said = await screen.findByText(/^Publication retirée\. La copie publique est en cours/);
    expect(said.closest("[role='status']")).toBeTruthy();
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", WHY));
    expect((await facts())["Retirée le"]).toBe("28 décembre 2026");
    const section = await portal();
    expect(section.getByText("Retirée", { exact: true })).toBeTruthy();
    expect(section.queryByRole("button", { name: ACTION })).toBeNull();
    expect(section.queryByRole("link", { name: /Voir sur le portail/ })).toBeNull();
    expect(document.activeElement).toBe(section.getByRole("heading", { name: "Sur le portail" }));
    expect(section.getByRole("link", { name: "Préparer une publication" })).toBeTruthy();
    // No blank form in the place of what was withdrawn; the reason is nowhere else.
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    expect(window.location.search).toBe(`?request=${REQ}`);
    expect(sent()).toHaveLength(1);
    expect(sent()[0]?.url).not.toContain("retrait");
    expect(JSON.stringify([{ ...localStorage }, { ...sessionStorage }])).not.toContain(WHY);
    expect(JSON.stringify(log.mock.calls)).not.toContain(WHY);
    await expectAccessible();
  });

  it("the old state does not stay while everything is read again", async () => {
    const { fetch } = world();
    const { confirm } = await openDialog(WHY);
    fetch.mockClear();
    hold(fetch, "GET");
    fireEvent.click(confirm());
    await closed();
    const section = await portal();
    expect(section.getByText("Retirée", { exact: true })).toBeTruthy();
    expect(screen.queryByText("Publiée", { exact: true })).toBeNull();
    expect(section.queryByRole("link", { name: /Voir sur le portail/ })).toBeNull();
    for (const end of ["/publications", PUB, "/history", REQ, "/publication-requests"]) {
      await waitFor(() => expect(reads(fetch, end)).toBeGreaterThan(0));
    }
  });

  it("not the author: withdrawn, with no way to prepare; no reason if the API keeps it", async () => {
    world(undefined, {
      author: false,
      publications: [publication({ can: { ...NONE, withdraw: true } })],
      history: [event("WITHDRAWN", "28")],
    });
    const { confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    expect(await screen.findByText(/^Publication retirée\./)).toBeTruthy();
    await waitFor(async () => expect(await facts()).toHaveProperty("Retirée le"));
    expect(await facts()).not.toHaveProperty("Motif");
    expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
  });

  it("lost, tried again: the same key, then another once the reason changes", async () => {
    let down = true;
    const { keys, sent } = world(() => (down ? problem(503, "DOWN") : null));
    const { dialog, field, confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    expect(await dialog.findByText(LOST)).toBeTruthy();
    expect(field.value).toBe(WHY);
    fireEvent.click(dialog.getByRole("button", { name: "Réessayer" }));
    await waitFor(() => expect(sent()).toHaveLength(2));
    await settle();
    await dialog.findByText(LOST);
    fireEvent.change(field, { target: { value: `${WHY} Bis.` } });
    await waitFor(() => expect(dialog.queryByText(LOST)).toBeNull());
    down = false;
    fireEvent.click(confirm());
    await closed();
    const [first, second, third] = keys();
    expect(first).toBeTruthy();
    expect(second).toBe(first);
    expect(third).not.toBe(first);
  });

  it("422 on the reason: said under the field, which takes the focus", async () => {
    world(() =>
      problem(422, "VALIDATION_ERROR", { errors: [{ field: "reason", code: "LENGTH" }] }),
    );
    const { dialog, field, confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    expect(await dialog.findByText(LENGTH)).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(field));
    expect(field.value).toBe(WHY);
  });

  it("409, withdrawn elsewhere: the dialog closes, the state is read again", async () => {
    const other = "Demande de la communauté, reçue par courrier.";
    const { end } = world(() => {
      end(other);
      return problem(409, "PUBLICATION_INVALID_TRANSITION");
    });
    const { confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    await closed();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "Cette publication a changé d'état entre-temps. Votre action n'a pas été faite. Voici son état actuel.",
    );
    await waitFor(() => expect(document.activeElement).toBe(alert));
    await waitFor(async () => expect(await facts()).toHaveProperty("Motif", other));
    expect(screen.queryByText(/^Publication retirée\./)).toBeNull();
    expect(await screen.findByRole("link", { name: "Préparer une publication" })).toBeTruthy();
  });

  it("403 MFA_REQUIRED: the dialog gives way to the second-factor banner", async () => {
    world(() => problem(403, "MFA_REQUIRED"));
    const { confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    await closed();
    const banner = await screen.findByRole("button", {
      name: "Se reconnecter avec un second facteur",
    });
    await waitFor(() => expect(document.activeElement).toBe(banner));
  });

  it("while sending, the reason cannot change and keeps the focus", async () => {
    const { fetch } = world();
    const { field, confirm } = await openDialog(WHY);
    hold(fetch, "POST");
    field.focus();
    expect(field.readOnly).toBe(false);
    fireEvent.click(confirm());
    await waitFor(() => expect(field.readOnly).toBe(true));
    expect(document.activeElement).toBe(field);
  });
});

const CHANGED = "Cette publication a changé d'état entre-temps. Votre action n'a pas été faite.";
const GONE = "Cette publication est introuvable. Elle n'existe pas, ou vous n'y avez pas accès.";

describe("withdrawing: refused, and what was read before (E12.5b, QA)", () => {
  /** Nothing of the state read before the refusal. */
  function nothingStale() {
    expect(screen.queryByText("Publiée", { exact: true })).toBeNull();
    expect(screen.queryByText("Carnets du marché")).toBeNull();
    expect(screen.queryByRole("button", { name: ACTION })).toBeNull();
    expect(screen.queryByRole("link", { name: /Voir sur le portail/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
  }

  it("409, the reads slow: the action is said not done, no state before it is read", async () => {
    const { fetch } = world(() => problem(409, "PUBLICATION_INVALID_TRANSITION"));
    const { confirm } = await openDialog(WHY);
    hold(fetch, "GET");
    fireEvent.click(confirm());
    await closed();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(CHANGED);
    await waitFor(() => expect(document.activeElement).toBe(alert));
    nothingStale();
  });

  it.each([
    ["list", "/api/v1/publications"],
    ["publication", `/api/v1/publications/${PUB}`],
  ])("409, the %s cannot be read: said, tried again, then the state", async (_name, failing) => {
    let refused = false;
    let down = true;
    const { end } = world(
      () => {
        end("Reçu par courrier.");
        refused = true;
        return problem(409, "PUBLICATION_INVALID_TRANSITION");
      },
      { answer: (path) => (refused && down && path === failing ? problem(503, "DOWN") : null) },
    );
    const { confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    await closed();
    const retry = await screen.findByRole("button", { name: "Réessayer" });
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain(`${CHANGED} Son état actuel n'a pas pu être relu.`);
    nothingStale();
    await expectAccessible();
    down = false;
    retry.focus();
    fireEvent.click(retry);
    await waitFor(() => expect(alert.textContent).toBe(`${CHANGED} Voici son état actuel.`));
    expect((await portal()).getByText("Retirée", { exact: true })).toBeTruthy();
    expect(document.activeElement).toBe(alert);
  });

  it.each([
    ["the list comes back empty", (path: string) => path === "/api/v1/publications"],
    ["every read is a 404", (path: string) => path.startsWith("/api/v1/publications")],
  ])("404, %s: said on the screen, nothing else, no blank form", async (name, matches) => {
    let refused = false;
    const { fetch } = world(
      () => {
        refused = true;
        return problem(404, "NOT_FOUND");
      },
      {
        answer: (path) => {
          if (!refused || !matches(path)) return null;
          return name.includes("empty")
            ? json({ items: [], next_cursor: null })
            : problem(404, "NOT_FOUND");
        },
      },
    );
    const { confirm } = await openDialog(WHY);
    fetch.mockClear();
    fireEvent.click(confirm());
    await closed();
    const alert = await screen.findByRole("alert");
    await waitFor(() => expect(reads(fetch, "/publications")).toBeGreaterThan(0));
    await settle();
    expect(alert.isConnected && alert.textContent).toBe(GONE);
    expect(document.activeElement).toBe(alert);
    nothingStale();
    expect(screen.queryByText(/Chargement|n'est pas publié/)).toBeNull();
    await expectAccessible();
  });
});

describe("withdrawn: what follows (E12.5b, QA)", () => {
  it("« Préparer une publication »: the title takes the focus, the success is no longer said", async () => {
    world();
    const { confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    await closed();
    await screen.findByText(/^Publication retirée\./);
    const link = await screen.findByRole("link", { name: "Préparer une publication" });
    link.focus();
    fireEvent.click(link);
    expect(await screen.findByLabelText(/^Titre public/)).toBeTruthy();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })),
    );
    expect(screen.queryByText(/^Publication retirée\./)).toBeNull();
    expect((await portal()).getByText("Retirée", { exact: true })).toBeTruthy();
  });

  it("« Voir la demande de publication »: the title takes the focus", async () => {
    world(undefined, {
      answer: (path) => {
        if (path === "/api/v1/publication-requests") {
          return json({ items: [request({ id: P2 })], next_cursor: null });
        }
        return path.endsWith(P2) ? json(request({ id: P2 }), 200, { ETag: '"r2"' }) : null;
      },
    });
    const { confirm } = await openDialog(WHY);
    fireEvent.click(confirm());
    const link = await screen.findByRole("link", { name: "Voir la demande de publication" });
    link.focus();
    fireEvent.click(link);
    expect(await screen.findByLabelText(/^Titre public/)).toBeTruthy();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })),
    );
  });

  it("found withdrawn on a mere reread: no blank form unasked", async () => {
    const { fetch, end } = world();
    await opener();
    end("Reçu par courrier.");
    // The network comes back: everything is read again.
    setNetwork(false);
    setNetwork(true);
    expect(await screen.findByRole("link", { name: "Préparer une publication" })).toBeTruthy();
    expect((await portal()).getByText("Retirée", { exact: true })).toBeTruthy();
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    await waitFor(() => expect(window.location.search).toBe(`?request=${REQ}`));
    expect(reads(fetch, "/publications")).toBeGreaterThan(1);
  });

  it("already withdrawn on arrival, no request in the address: the form is there", async () => {
    world(undefined, { publications: [withdrawn()] });
    expect(await screen.findByLabelText(/^Titre public/)).toBeTruthy();
    expect(window.location.search).toBe("");
  });
});

describe("withdrawing: without the network (E12.5b)", () => {
  it("the button stays, inactive, and says why", async () => {
    world();
    const button = await opener();
    setNetwork(false);
    await waitFor(() => expect(button.getAttribute("aria-disabled")).toBe("true"));
    const why = document.getElementById(button.getAttribute("aria-describedby") ?? "");
    expect(why?.textContent).toContain("Vous êtes hors connexion.");
    fireEvent.click(button);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("cut while the dialog is open: said in it, nothing sent, then or later", async () => {
    const { sent } = world();
    const { confirm } = await openDialog(WHY);
    setNetwork(false);
    await waitFor(() => expect(confirm().getAttribute("aria-disabled")).toBe("true"));
    const why = document.getElementById(confirm().getAttribute("aria-describedby") ?? "");
    expect(why?.textContent).toBe(
      "Vous êtes hors connexion. La publication ne peut pas être retirée sans réseau.",
    );
    fireEvent.click(confirm());
    await settle();
    setNetwork(true);
    await settle();
    expect(sent()).toHaveLength(0);
  });
});

it("another request under way: withdrawing leads to it, not to a new one", async () => {
  world(undefined, {
    answer: (path) =>
      path === "/api/v1/publication-requests"
        ? json({ items: [request({ id: P2 })], next_cursor: null })
        : null,
  });
  const { confirm } = await openDialog(WHY);
  fireEvent.click(confirm());
  expect(await screen.findByRole("link", { name: "Voir la demande de publication" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
});
