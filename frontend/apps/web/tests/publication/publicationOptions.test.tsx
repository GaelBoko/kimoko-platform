// E12.5d: changing the options of a publication from "Sur le portail".
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { afterEach, describe, expect, it } from "vitest";

import { expiresToIso } from "../../src/features/publication/mutations";
import { problem } from "../importsFixtures";
import { expectAccessible, hold, json, resetBetweenTests, setNetwork } from "../support";
import { P1 } from "./fixtures";
import {
  facts,
  NONE,
  open,
  portal,
  PUB,
  type Publication,
  publication,
  SCREEN,
  withdrawn,
  type World,
} from "./portalWorld";

resetBetweenTests();
afterEach(() => setNetwork(true));

const ACTION = "Modifier les options";
const SAVE = "Enregistrer les options";
const SAVED = "Options enregistrées. Le portail sera mis à jour dans un moment.";
const LOST = /^L'action n'a pas abouti\. Vérifiez votre connexion, puis réessayez/;
const ELSEWHERE = /^Cette publication a été modifiée ailleurs depuis que vous l'avez ouverte\./;
const CHANGED =
  "Cette publication a changé d'état entre-temps. Votre action n'a pas été faite. Voici son état actuel.";
const SELECTION: World["request"] = {
  scope: [
    { type: "document", excluded: false },
    { type: "page", page_id: P1, excluded: false },
  ],
};

/** The API with its versions: a `PATCH` applies, or answers 412 to another version. */
function world(refuse: () => Response | null = () => null, more: World = {}) {
  let current: Publication = more.publications?.[0] ?? publication();
  let version = 1;
  const publications = [current];
  const set = (patch: Partial<Publication>) => {
    current = { ...current, ...patch };
    publications[0] = current;
    version += 1;
  };
  const etag = () => ({ ETag: `"v${version}"` });
  const fetch = open(SCREEN, {
    ...more,
    publications,
    answer: (path, url) =>
      more.answer?.(path, url) ??
      (path === `/api/v1/publications/${PUB}` ? json(current, 200, etag()) : null),
  });
  const base = fetch.getMockImplementation();
  const bodies: unknown[] = [];
  const sent: Request[] = [];
  /** What the API does with a request it accepts. */
  const apply = async (request: Request) => {
    if (request.headers.get("If-Match") !== etag().ETag) return problem(412, "VERSION_CONFLICT");
    set((await request.clone().json()) as Partial<Publication>);
    return json(current, 200, etag());
  };
  fetch.mockImplementation(async (request: Request) => {
    if (request.method !== "PATCH") return (await base?.(request)) as Response;
    sent.push(request);
    bodies.push(await request.clone().json());
    return refuse() ?? (await apply(request));
  });
  return { fetch, sent, bodies, set, apply };
}

const opener = async () => (await portal()).findByRole("button", { name: ACTION });
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));
const closed = () =>
  waitFor(() =>
    expect(screen.queryByRole("form", { name: "Options de la publication" })).toBeNull(),
  );

async function openForm() {
  fireEvent.click(await opener());
  const form = within(await screen.findByRole("form", { name: "Options de la publication" }));
  return {
    form,
    download: form.getByLabelText<HTMLSelectElement>("Téléchargement"),
    expires: form.getByLabelText<HTMLInputElement>(/^Fin de la publication/),
    future: () => form.queryByLabelText<HTMLInputElement>(/^Inclure aussi les pages archivées/),
    save: () => form.getByRole("button", { name: SAVE }),
    cancel: () => form.getByRole("button", { name: "Annuler" }),
  };
}
const type = (field: HTMLElement, value: string) => fireEvent.change(field, { target: { value } });
const heading = () => screen.getByRole("heading", { name: "Sur le portail" });
/** The network comes back: everything is read again. */
async function reconnect() {
  setNetwork(false);
  await settle();
  setNetwork(true);
  await settle();
}

describe("the options: who, and the form (E12.5d)", () => {
  it("offered by `can.update` alone", async () => {
    world(undefined, { publications: [publication({ can: { ...NONE, withdraw: true } })] });
    await facts();
    expect(screen.queryByRole("button", { name: ACTION })).toBeNull();
  });

  it("not the author, but allowed: the current options, no other action, no axe violation", async () => {
    world(undefined, { author: false });
    const { form, download, expires, future } = await openForm();
    await waitFor(() => expect(document.activeElement).toBe(download));
    expect([download.value, expires.value]).toEqual(["view_only", "2027-03-31"]);
    expect(future()?.checked).toBe(true);
    expect(form.getByText(/^Le titre public, la licence et les pages choisies/)).toBeTruthy();
    const section = await portal();
    expect(section.queryByRole("button", { name: "Retirer la publication" })).toBeNull();
    expect(section.queryByRole("term")).toBeNull();
    await expectAccessible();
  });

  it("a selection: nothing asked of the pages archived later, nothing sent of them", async () => {
    const { bodies } = world(undefined, { request: SELECTION });
    const { download, future, save } = await openForm();
    expect(future()).toBeNull();
    type(download, "download_allowed");
    fireEvent.click(save());
    await closed();
    expect(bodies).toEqual([{ download_terms: "download_allowed" }]);
  });

  it("given up, or nothing changed: nothing sent, the focus back on the button", async () => {
    const { sent } = world();
    const first = await openForm();
    type(first.download, "download_allowed");
    fireEvent.click(first.cancel());
    await closed();
    await waitFor(async () => expect(document.activeElement).toBe(await opener()));
    const again = await openForm();
    expect(again.download.value).toBe("view_only");
    fireEvent.click(again.save());
    await closed();
    expect(document.activeElement).toBe(await opener());
    expect(sent).toHaveLength(0);
  });
});

describe("the options: saved (E12.5d)", () => {
  it("only what changed, once, on the version read; said, shown, the focus on the section", async () => {
    const { sent, bodies } = world();
    const { download, expires, future, save } = await openForm();
    type(download, "download_allowed");
    type(expires, "2027-06-30");
    fireEvent.click(future() as HTMLElement);
    // A double click sends once.
    fireEvent.click(save());
    fireEvent.click(save());
    await closed();
    expect((await screen.findByText(SAVED)).closest("[role='status']")).toBeTruthy();
    expect(document.activeElement).toBe(heading());
    expect(await facts()).toMatchObject({
      Téléchargement: "Téléchargement autorisé",
      "Fin de la publication": "30 juin 2027",
      "Pages archivées plus tard": "Non incluses",
    });
    expect(bodies).toEqual([
      {
        download_terms: "download_allowed",
        expires_at: expiresToIso("2027-06-30"),
        include_future_pages: false,
      },
    ]);
    expect(sent[0]?.headers.get("If-Match")).toBe('"v1"');
    expect(sent[0]?.headers.has("Idempotency-Key")).toBe(false);
    await expectAccessible();
  });

  it("no date any more: `null`, and the next change goes with the new version", async () => {
    const { sent, bodies } = world();
    const first = await openForm();
    type(first.expires, "");
    fireEvent.click(first.save());
    await closed();
    expect(await facts()).not.toHaveProperty("Fin de la publication");
    const again = await openForm();
    expect(screen.queryByText(SAVED)).toBeNull();
    fireEvent.click(again.future() as HTMLElement);
    fireEvent.click(again.save());
    await closed();
    expect(bodies).toEqual([{ expires_at: null }, { include_future_pages: false }]);
    expect(sent[1]?.headers.get("If-Match")).toBe('"v2"');
  });

  it("suspended: said to apply once resumed", async () => {
    world(undefined, { publications: [publication({ state: "suspended" })] });
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    expect(await screen.findByText(/à la reprise de la publication\.$/)).toBeTruthy();
    expect(screen.queryByText(SAVED)).toBeNull();
  });

  it("while sending, nothing changes nor is given up", async () => {
    const { fetch } = world();
    const { download, save, cancel } = await openForm();
    type(download, "download_allowed");
    hold(fetch, "PATCH");
    fireEvent.click(save());
    await waitFor(() => expect(save().getAttribute("aria-disabled")).toBe("true"));
    type(download, "view_only");
    fireEvent.click(cancel());
    expect(download.value).toBe("download_allowed");
  });
});

describe("the options: refused (E12.5d)", () => {
  it("a past date: said under it, which takes the focus, the choices kept", async () => {
    world(() =>
      problem(422, "VALIDATION_ERROR", {
        errors: [{ field: "expires_at", code: "NOT_IN_THE_FUTURE" }],
      }),
    );
    const { form, expires, save } = await openForm();
    type(expires, "2026-12-01");
    fireEvent.click(save());
    const said = await form.findByText("La date de fin doit être dans le futur.");
    await waitFor(() => expect(document.activeElement).toBe(expires));
    expect(expires.getAttribute("aria-describedby")).toContain(said.id);
    expect(expires.value).toBe("2026-12-01");
    await expectAccessible();
    type(expires, "2027-06-30");
    await waitFor(() => expect(expires.getAttribute("aria-invalid")).toBeNull());
  });

  it("412: said, nothing sent again; reloaded, the current values", async () => {
    const { sent, set, bodies } = world();
    const { download, expires, save } = await openForm();
    type(download, "download_allowed");
    set({ expires_at: "2027-09-15T10:00:00Z" });
    // Read again meanwhile: the choices are still made on the version first seen.
    await reconnect();
    expect(download.value).toBe("download_allowed");
    fireEvent.click(save());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(ELSEWHERE);
    await waitFor(() => expect(document.activeElement).toBe(alert));
    await expectAccessible();
    type(expires, "2027-10-01");
    expect(screen.getByText(ELSEWHERE)).toBeTruthy();
    fireEvent.click(within(alert).getByRole("button", { name: "Recharger la publication" }));
    await waitFor(() => expect(expires.value).toBe("2027-09-15"));
    expect(download.value).toBe("view_only");
    await waitFor(() => expect(screen.queryByText(ELSEWHERE)).toBeNull());
    expect(document.activeElement).toBe(download);
    expect(sent).toHaveLength(1);
    type(download, "download_allowed");
    fireEvent.click(save());
    await screen.findByText(SAVED);
    expect(bodies[1]).toEqual({ download_terms: "download_allowed" });
  });

  it("412, withdrawn elsewhere: reloaded, the form goes and its state is said", async () => {
    const { set } = world();
    const { download, save } = await openForm();
    type(download, "download_allowed");
    set(withdrawn());
    fireEvent.click(save());
    fireEvent.click(await screen.findByRole("button", { name: "Recharger la publication" }));
    await closed();
    const alert = await screen.findByRole("alert");
    await waitFor(() => expect(alert.textContent).toBe(CHANGED));
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect((await portal()).getByText("Retirée", { exact: true })).toBeTruthy();
  });

  it("409: the form goes, the state is read again", async () => {
    const { set } = world(() => {
      set(withdrawn());
      return problem(409, "PUBLICATION_INVALID_TRANSITION");
    });
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    await closed();
    const alert = await screen.findByRole("alert");
    await waitFor(() => expect(alert.textContent).toBe(CHANGED));
    expect(document.activeElement).toBe(alert);
    expect(screen.queryByRole("button", { name: ACTION })).toBeNull();
  });

  it("404: nothing left of the publication", async () => {
    world(() => problem(404, "NOT_FOUND"));
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/^Cette publication est introuvable\./);
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect(screen.queryByText("Carnets du marché")).toBeNull();
  });

  it("403: the right is missing, no « Réessayer »", async () => {
    world(() => problem(403, "FORBIDDEN_ACTION"));
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/^Vous n'avez pas le droit de faire cette action/);
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("403 MFA_REQUIRED: the second-factor banner takes the focus", async () => {
    world(() => problem(403, "MFA_REQUIRED"));
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    const banner = await screen.findByRole("button", {
      name: "Se reconnecter avec un second facteur",
    });
    await waitFor(() => expect(document.activeElement).toBe(banner));
    expect(screen.queryByRole("alert")?.textContent ?? "").not.toMatch(/droit/);
  });
});

describe("the options: a bad date, the right lost (E12.5d, QA)", () => {
  it("a date not finished: « Réessayer » sends nothing either", async () => {
    const { bodies } = world(() => problem(503, "DOWN"));
    const { download, expires, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    const alert = await screen.findByRole("alert");
    // As the browser does of a date without its year, which it does not give as a change.
    expires.setCustomValidity("incomplete");
    fireEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    await settle();
    expect(bodies).toHaveLength(1);
  });

  it("a year of five digits: not sent", async () => {
    const { bodies } = world();
    const { expires, save } = await openForm();
    type(expires, "12028-03-01");
    fireEvent.click(save());
    await settle();
    expect(expires.validity.valid).toBe(false);
    expect(bodies).toHaveLength(0);
  });

  it("the right lost, choices made: the form goes, and it is said", async () => {
    const { set, bodies } = world();
    const { download } = await openForm();
    type(download, "download_allowed");
    set({ can: NONE });
    await reconnect();
    await closed();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "Vous n'avez pas le droit de faire cette action sur cette publication.",
    );
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect((await portal()).getByText("Publiée", { exact: true })).toBeTruthy();
    expect(bodies).toHaveLength(0);
  });
});

describe("the options: the answer lost (E12.5d)", () => {
  it("not saved, tried again: the choices kept, then saved", async () => {
    let down = true;
    const { bodies } = world(() => (down ? problem(503, "DOWN") : null));
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(LOST);
    expect(download.value).toBe("download_allowed");
    down = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    await screen.findByText(SAVED);
    expect(document.activeElement).toBe(heading());
    expect(bodies).toEqual([bodies[0], bodies[0]]);
  });

  /** The first sending is saved, but its answer never comes. */
  function savedUnsaid() {
    const made = world();
    const answer = made.fetch.getMockImplementation();
    let first = true;
    made.fetch.mockImplementation(async (request: Request) => {
      const response = (await answer?.(request)) as Response;
      if (request.method !== "PATCH" || !first) return response;
      first = false;
      return problem(503, "DOWN");
    });
    return made;
  }

  it("saved all the same, tried again: done, not a conflict", async () => {
    const { sent } = savedUnsaid();
    const { download, expires, save } = await openForm();
    type(download, "download_allowed");
    type(expires, "2027-06-30");
    fireEvent.click(save());
    fireEvent.click(await screen.findByRole("button", { name: "Réessayer" }));
    await screen.findByText(SAVED);
    expect(screen.queryByText(ELSEWHERE)).toBeNull();
    expect(sent).toHaveLength(2);
    expect((await facts())["Fin de la publication"]).toBe("30 juin 2027");
  });

  it("saved all the same, the choice then taken back: never passed over in silence", async () => {
    const { bodies } = savedUnsaid();
    const { download, save } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    await screen.findByText(LOST);
    type(download, "view_only");
    fireEvent.click(save());
    expect(await screen.findByText(ELSEWHERE)).toBeTruthy();
    expect(bodies[1]).toEqual({ download_terms: "view_only" });
  });

  it("saved all the same, given up: the options are read again", async () => {
    savedUnsaid();
    const { download, save, cancel } = await openForm();
    type(download, "download_allowed");
    fireEvent.click(save());
    await screen.findByText(LOST);
    fireEvent.click(cancel());
    await closed();
    await waitFor(async () =>
      expect((await facts())["Téléchargement"]).toBe("Téléchargement autorisé"),
    );
    expect(document.activeElement).toBe(await opener());
  });
});

describe("the options: meanwhile, and without the network (E12.5d)", () => {
  it("read again, untouched: the form follows", async () => {
    const { set, sent } = world();
    const { download, expires, save } = await openForm();
    set({ expires_at: "2027-09-15T10:00:00Z" });
    await reconnect();
    await waitFor(() => expect(expires.value).toBe("2027-09-15"));
    type(download, "download_allowed");
    fireEvent.click(save());
    await screen.findByText(SAVED);
    expect(sent[0]?.headers.get("If-Match")).toBe('"v2"');
  });

  it("the button stays, inactive, and says why", async () => {
    world();
    const button = await opener();
    setNetwork(false);
    await waitFor(() => expect(button.getAttribute("aria-disabled")).toBe("true"));
    const why = document.getElementById(button.getAttribute("aria-describedby") ?? "");
    expect(why?.textContent).toContain("Vous êtes hors connexion.");
    fireEvent.click(button);
    expect(screen.queryByRole("form", { name: "Options de la publication" })).toBeNull();
  });

  it("cut while the form is open: said in it, nothing sent, then or later", async () => {
    const { sent } = world();
    const { download, save } = await openForm();
    type(download, "download_allowed");
    setNetwork(false);
    await waitFor(() => expect(save().getAttribute("aria-disabled")).toBe("true"));
    const why = document.getElementById(save().getAttribute("aria-describedby") ?? "");
    expect(why?.textContent).toBe(
      "Vous êtes hors connexion. Les options ne peuvent pas être enregistrées sans réseau.",
    );
    fireEvent.click(save());
    await settle();
    setNetwork(true);
    await settle();
    expect(sent).toHaveLength(0);
    expect(download.value).toBe("download_allowed");
  });
});
