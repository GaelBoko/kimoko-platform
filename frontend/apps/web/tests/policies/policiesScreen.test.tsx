// E10.5c: the check rules screen — reading, changing a rule, refusals, offline, accessibility.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import {
  type Api,
  expectAccessible,
  fakeClient,
  hold,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "../support";
import { type Policy, seed } from "./fixtures";

resetBetweenTests();
beforeAll(async () => {
  await import("../../src/features/session/PoliciesRoute");
}, 60_000);

const ORG = "0193a000-0000-7000-8000-00000000000b";
const PATH = "/publication-policies";
const LIST = "/api/v1/admin/publication-policies";
const UUID7 = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

const organization = { id: ORG, slug: "musee", name: "Musée du fleuve", is_main: false };
const me = {
  id: "0193a000-0000-7000-8000-0000000000ff",
  display_name: "Admin Dev",
  email: "admin@dev.local",
  orcid: null,
  locale: "fr",
  platform_roles: [],
  pending_invitations: [],
  default_organization_id: ORG,
  memberships: [{ organization, roles: ["org_admin"] }],
};

const problem = (status: number, code: string, extra: Record<string, unknown> = {}) =>
  json({ status, code, ...extra }, status);

type Answer = (request: Request, path: string) => Response | null;

/** The profile, the organization (`can`), the list read by `read`; `answer` takes the rest. */
function api(read: () => Response, answer: Answer = () => null, settings = true): Api {
  return (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/me") return json(me);
    if (path === `/api/v1/organizations/${ORG}`) {
      return json({
        ...organization,
        hosting_country: "CG",
        public_profile: {},
        settings: null,
        can: { manage_members: true, manage_settings: settings },
      });
    }
    const custom = answer(request, path);
    if (custom !== null) return custom;
    if (path === LIST && request.method === "GET") return read();
    return problem(404, "NOT_FOUND");
  };
}

let rules: Policy[] = [];
const list = () => json({ items: rules });

function open(answer: Answer = () => null, read: () => Response = list) {
  const fetch = serve(api(read, answer));
  window.history.replaceState(null, "", PATH);
  renderApp(fakeClient(signedIn()), PATH);
  return fetch;
}

/** The PUT answers with the rule `next` makes of it, kept for the next reads. */
function acceptWith(next: (code: string) => Policy): Answer {
  return (request, path) => {
    if (request.method !== "PUT") return null;
    const code = decodeURIComponent(path.split("/").pop() ?? "");
    const policy = next(code);
    rules = rules.map((p) => (p.code === code ? policy : p));
    return json(policy);
  };
}

const puts = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method === "PUT");
const bodyOfCall = async (request: Request) => (await request.clone().json()) as unknown;
const keyOf = (request: Request) => request.headers.get("Idempotency-Key");

const title = () =>
  screen.findByRole("heading", { level: 1, name: "Règles de contrôle de publication" });
const table = () => screen.getByRole("table", { name: "Règles de contrôle, groupées par famille" });
/** The row of a rule (not the heading of a family, which may bear the same word). */
const row = (name: string) =>
  within(table())
    .getAllByRole("rowheader", { name: new RegExp(`^${name}`) })
    .find((cell) => cell.getAttribute("scope") === "row")
    ?.closest("tr") as HTMLElement;
const editButton = (name: string) =>
  screen.getByRole("button", { name: `Modifier la règle « ${name} »` });
const save = () => screen.getByRole("button", { name: "Enregistrer" });
/** The live region of the open form. */
const formStatus = () => document.querySelector("form [role=status]") as HTMLElement;

function network(online: boolean) {
  vi.stubGlobal("navigator", { ...navigator, onLine: online });
  act(() => {
    window.dispatchEvent(new Event(online ? "online" : "offline"));
  });
}
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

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

function narrow() {
  vi.stubGlobal("matchMedia", (media: string) => ({
    matches: false,
    media,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

async function ready() {
  await title();
  await screen.findByRole("table");
}

describe("check rules: link and reading (E10.5c)", () => {
  it("offers the link only with manage_settings", async () => {
    rules = seed();
    serve(api(list));
    renderApp(fakeClient(signedIn()));
    fireEvent.click(await screen.findByRole("link", { name: "Règles de contrôle de publication" }));
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Retour à l'accueil" }));
    expect(await screen.findByRole("heading", { name: "Musée du fleuve" })).toBeTruthy();
  });

  it("hides the link without manage_settings", async () => {
    serve(api(list, () => null, false));
    renderApp(fakeClient(signedIn()));
    expect(await screen.findByRole("link", { name: "Gérer les membres" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Règles de contrôle de publication" })).toBeNull();
  });

  it("says the rules are loading", async () => {
    rules = seed();
    const fetch = open();
    // The list never answers; the profile and the organization do.
    const answer = fetch.getMockImplementation();
    fetch.mockImplementation((request: Request) =>
      new URL(request.url).pathname === LIST
        ? new Promise<Response>(() => undefined)
        : (answer?.(request) as Promise<Response>),
    );
    expect(await screen.findByText("Chargement des règles de contrôle…")).toBeTruthy();
    expect(screen.getByText("Chargement des règles de contrôle…").getAttribute("role")).toBe(
      "status",
    );
  });

  it("shows a table grouped by family, with words only (canary)", async () => {
    rules = seed({
      "privacy.pii": { source: "organization", version: 2, parameters: { high_confidence: 0.95 } },
    });
    open();
    await ready();
    expect(within(table()).getByText("Règles de contrôle, groupées par famille").tagName).toBe(
      "CAPTION",
    );
    const headers = within(table()).getAllByRole("columnheader");
    expect(headers.map((h) => h.getAttribute("scope"))).toEqual(Array(6).fill("col"));
    expect(within(table()).getAllByRole("rowheader")).toHaveLength(14 + 9);
    expect(
      within(row("Données personnelles")).getByText("Réglage de l'organisation, version 2"),
    ).toBeTruthy();
    expect(row("Données personnelles").textContent).toContain("95\u00a0%");
    expect(within(row("Lisibilité")).getByText("Valeur par défaut")).toBeTruthy();
    expect(within(row("Pages archivées")).getByText("Aucun")).toBeTruthy();
    expect(within(row("Fiches de personnes vivantes")).getByText("Prévue en phase 2")).toBeTruthy();
    expect(screen.getAllByText("Un échec refuse définitivement la demande.")).toHaveLength(2);
    // Four rules can be changed.
    expect(screen.getAllByRole("button", { name: /^Modifier la règle/ })).toHaveLength(4);
    const text = document.body.textContent ?? "";
    expect(text).not.toContain("NOM-SERVEUR-CANARI");
    for (const code of [
      "privacy.pii",
      "sources.unsourced",
      "integrity",
      "blocking",
      "warning",
      "info",
      "organization",
      "high_confidence",
      "min_quality_score",
      "global",
    ]) {
      expect(text).not.toContain(code);
    }
  });

  it("shows cards on a narrow screen, a heading per family and per rule", async () => {
    narrow();
    rules = seed();
    open();
    await title();
    expect(await screen.findByRole("heading", { level: 2, name: "Intégrité" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(9);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(14);
    expect(screen.getAllByText("Seuil : Aucun")).toHaveLength(12);
  });

  it("says when there is no rule", async () => {
    rules = [];
    open();
    expect(await screen.findByText(/^Aucune règle de contrôle n'est disponible/)).toBeTruthy();
  });

  it("offers to try again a read that failed (5xx)", async () => {
    rules = seed();
    let fail = true;
    open(undefined, () => (fail ? problem(503, "UNAVAILABLE") : list()));
    expect(
      await screen.findByText(/^Les règles n'ont pas pu être chargées/, {}, { timeout: 8000 }),
    ).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    await ready();
  });

  it("says the right is missing (403), without trying again", async () => {
    open(undefined, () => problem(403, "FORBIDDEN_ACTION"));
    expect(await screen.findByText(/^Vous n'avez pas le droit de gérer les règles/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("leaves the second factor to the banner (403 MFA_REQUIRED)", async () => {
    open(undefined, () => problem(403, "MFA_REQUIRED"));
    expect(await screen.findByText(/second facteur d'authentification/)).toBeTruthy();
    await title();
    expect(screen.getByText(/^Ces règles vérifient chaque demande/)).toBeTruthy();
    expect(screen.queryByText(/^Vous n'avez pas le droit/)).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says the rules cannot be found (404), without trying again", async () => {
    open(undefined, () => problem(404, "NOT_FOUND"));
    expect(await screen.findByText(/^Les règles de contrôle sont introuvables/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });
});

const updated = (code: string, patch: Partial<Policy>) => {
  const before = rules.find((p) => p.code === code) as Policy;
  return { ...before, source: "organization", version: before.version + 1, ...patch };
};

describe("check rules: changing a rule (E10.5c)", () => {
  it("opens one form at a time; cancel gives the focus back", async () => {
    rules = seed();
    open();
    await ready();
    fireEvent.click(editButton("Données personnelles"));
    const field = screen.getByLabelText("Seuil de confiance élevée (en %)");
    expect(document.activeElement).toBe(field);
    expect(editButton("Données personnelles").getAttribute("aria-expanded")).toBe("true");
    const other = editButton("Lisibilité");
    expect(other.getAttribute("aria-disabled")).toBe("true");
    expect(document.getElementById(other.getAttribute("aria-describedby") ?? "")?.textContent).toBe(
      "Terminez ou annulez la modification en cours.",
    );
    fireEvent.click(other);
    expect(screen.getAllByRole("group")).toHaveLength(1);
    expect(
      screen.getByText("Cette règle est bloquante : elle reste toujours active."),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("group")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(editButton("Données personnelles")));
  });

  it("saves a threshold: exact body, UUIDv7 key, said, stays open, focus on Fermer", async () => {
    rules = seed();
    const fetch = open(
      acceptWith((code) => updated(code, { parameters: { high_confidence: 0.9 } })),
    );
    await ready();
    fireEvent.click(editButton("Données personnelles"));
    fireEvent.change(screen.getByLabelText("Seuil de confiance élevée (en %)"), {
      target: { value: "90" },
    });
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
    const [put] = puts(fetch) as [Request];
    expect(new URL(put.url).pathname).toBe(`${LIST}/privacy.pii`);
    expect(await bodyOfCall(put)).toEqual({
      parameters: { high_confidence: 0.9 },
      is_active: true,
    });
    expect(keyOf(put)).toMatch(UUID7);
    expect(put.headers.get("If-Match")).toBeNull();
    await waitFor(() =>
      expect(formStatus().textContent).toBe(
        "Règle « Données personnelles » enregistrée (version 2).",
      ),
    );
    // QA 19: the form stays open, set to the answer, and « Fermer » takes the focus.
    const close = screen.getByRole("button", { name: "Fermer" });
    await waitFor(() => expect(document.activeElement).toBe(close));
    expect(screen.getByLabelText<HTMLInputElement>("Seuil de confiance élevée (en %)").value).toBe(
      "90",
    );
    expect(save().getAttribute("aria-disabled")).toBe("true");
    expect(row("Données personnelles").textContent).toContain("90\u00a0%");
    expect(
      within(row("Données personnelles")).getByText("Réglage de l'organisation, version 2"),
    ).toBeTruthy();
    // A new entry leaves the "saved" state; « Annuler » closes and gives the focus back.
    fireEvent.change(screen.getByLabelText("Seuil de confiance élevée (en %)"), {
      target: { value: "91" },
    });
    expect(formStatus().textContent).toBe("");
    expect(screen.queryByRole("button", { name: "Fermer" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("group")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(editButton("Données personnelles")));
  });

  it("switches legibility off keeping its threshold, then back on", async () => {
    rules = seed({ "quality.legibility": { parameters: { min_quality_score: 0.6 } } });
    const fetch = open(
      acceptWith((code) => {
        const before = rules.find((p) => p.code === code) as Policy;
        const off = before.is_active;
        return updated(code, { is_active: !off, can_disable: !off });
      }),
    );
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    expect(
      screen.getByLabelText<HTMLInputElement>("Qualité minimale du texte reconnu (en %)").value,
    ).toBe("60");
    fireEvent.click(screen.getByRole("checkbox", { name: "Règle active" }));
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
    expect(await bodyOfCall(puts(fetch)[0] as Request)).toEqual({
      parameters: { min_quality_score: 0.6 },
      is_active: false,
    });
    await waitFor(() =>
      expect(within(row("Lisibilité")).getByText("Désactivée par l'organisation")).toBeTruthy(),
    );
    // The form stayed open on the answer: the box is now off, ticking it switches back on.
    await screen.findByRole("button", { name: "Fermer" });
    fireEvent.click(screen.getByRole("checkbox", { name: "Règle active" }));
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(2));
    expect(await bodyOfCall(puts(fetch)[1] as Request)).toEqual({
      parameters: { min_quality_score: 0.6 },
      is_active: true,
    });
    expect(keyOf(puts(fetch)[1] as Request)).not.toBe(keyOf(puts(fetch)[0] as Request));
  });

  it("refuses 101 before sending", async () => {
    rules = seed();
    const fetch = open();
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    const field = screen.getByLabelText("Qualité minimale du texte reconnu (en %)");
    fireEvent.change(field, { target: { value: "101" } });
    fireEvent.click(save());
    expect(puts(fetch)).toHaveLength(0);
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(
      screen.getByText("Saisissez un nombre de 0 à 100, avec au plus une décimale."),
    ).toBeTruthy();
    expect(document.activeElement).toBe(field);
  });

  it("sends nothing when nothing changed", async () => {
    rules = seed();
    const fetch = open();
    await ready();
    fireEvent.click(editButton("Sources"));
    expect(save().getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(save());
    await settle();
    expect(puts(fetch)).toHaveLength(0);
  });

  it("offline: reads, says so, offers nothing, replays nothing", async () => {
    rules = seed();
    const fetch = open();
    await ready();
    fireEvent.click(editButton("Sources"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Règle active" }));
    network(false);
    const note = await within(screen.getByRole("main")).findByText(/^Vous êtes hors connexion/);
    expect(save().getAttribute("aria-disabled")).toBe("true");
    expect(save().getAttribute("aria-describedby")).toContain(note.id);
    fireEvent.click(save());
    const other = editButton("Lisibilité");
    expect(other.getAttribute("aria-disabled")).toBe("true");
    network(true);
    await settle();
    expect(puts(fetch)).toHaveLength(0);
    expect(table()).toBeTruthy();
  });

  it("sends one request on a double click", async () => {
    rules = seed();
    const fetch = open();
    await ready();
    hold(fetch, "PUT");
    fireEvent.click(editButton("Sources"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Règle active" }));
    fireEvent.click(save());
    fireEvent.click(save());
    await waitFor(() => expect(formStatus().textContent).toBe("Enregistrement en cours…"));
    expect(puts(fetch)).toHaveLength(1);
  });
});

describe("check rules: refusals (E10.5c)", () => {
  /** Opens Lisibilité, types `value`, saves; the PUT answers `refuse`. */
  async function refused(refuse: () => Response, value = "70") {
    rules = seed();
    let reads = 0;
    const fetch = open(
      (request) => (request.method === "PUT" ? refuse() : null),
      () => {
        reads += 1;
        return list();
      },
    );
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    const field = screen.getByLabelText("Qualité minimale du texte reconnu (en %)");
    fireEvent.change(field, { target: { value } });
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
    return { fetch, field, reads: () => reads };
  }

  it("403 FORBIDDEN_ACTION: said in the form, no retry", async () => {
    await refused(() => problem(403, "FORBIDDEN_ACTION"));
    const alert = await screen.findByText(/^Vous n'avez pas le droit de gérer les règles/);
    expect(alert.closest("[role=alert]")).toBe(document.activeElement);
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("403 MFA_REQUIRED: the banner only, the entry kept, a new key", async () => {
    const { fetch, field } = await refused(() => problem(403, "MFA_REQUIRED"));
    await screen.findByText(/second facteur d'authentification/);
    expect((field as HTMLInputElement).value).toBe("70");
    expect(screen.queryByText(/^L'enregistrement/)).toBeNull();
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(2));
    expect(keyOf(puts(fetch)[1] as Request)).not.toBe(keyOf(puts(fetch)[0] as Request));
  });

  it("404: the list read again, the form closed, said on the screen", async () => {
    const { reads } = await refused(() => problem(404, "NOT_FOUND"));
    const alert = await screen.findByText("Cette règle est introuvable. La liste a été relue.");
    await waitFor(() => expect(document.activeElement).toBe(alert.closest("[role=alert]")));
    expect(screen.queryByRole("group")).toBeNull();
    expect(reads()).toBeGreaterThan(1);
  });

  it("409 POLICY_NOT_WEAKENABLE: read again, the box takes the state read", async () => {
    rules = seed();
    let reads = 0;
    const fetch = open(
      (request) => {
        if (request.method !== "PUT") return null;
        // Meanwhile the rule became blocking on the platform.
        rules = seed({ "sources.unsourced": { severity: "blocking", can_disable: false } });
        return problem(409, "POLICY_NOT_WEAKENABLE");
      },
      () => {
        reads += 1;
        return list();
      },
    );
    await ready();
    fireEvent.click(editButton("Sources"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Règle active" }));
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
    expect(await screen.findByText(/^Votre organisation ne peut pas changer l'état/)).toBeTruthy();
    expect(reads).toBeGreaterThan(1);
    expect(screen.queryByRole("checkbox", { name: "Règle active" })).toBeNull();
  });

  it("422 OUT_OF_RANGE: said under the field, which takes the focus", async () => {
    const { field } = await refused(() =>
      problem(422, "VALIDATION_ERROR", {
        errors: [{ field: "parameters.min_quality_score", code: "OUT_OF_RANGE" }],
      }),
    );
    expect(
      await screen.findByText("Saisissez un nombre de 0 à 100, avec au plus une décimale."),
    ).toBeTruthy();
    expect(field.getAttribute("aria-invalid")).toBe("true");
    await waitFor(() => expect(document.activeElement).toBe(field));
  });

  it("422 UNKNOWN_PARAMETER: said in the form", async () => {
    await refused(() =>
      problem(422, "VALIDATION_ERROR", {
        errors: [{ field: "parameters.min_quality_score", code: "UNKNOWN_PARAMETER" }],
      }),
    );
    expect(await screen.findByText(/^Ce réglage n'est pas accepté pour cette règle/)).toBeTruthy();
  });

  it("412 VERSION_CONFLICT: read again, entry kept, a new key next", async () => {
    const { fetch, field, reads } = await refused(() => problem(412, "VERSION_CONFLICT"));
    expect(await screen.findByText(/^Cette règle a été modifiée en même temps/)).toBeTruthy();
    expect(reads()).toBeGreaterThan(1);
    expect((field as HTMLInputElement).value).toBe("70");
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(2));
    expect(keyOf(puts(fetch)[1] as Request)).not.toBe(keyOf(puts(fetch)[0] as Request));
  });

  it("a lost answer: Réessayer sends the same key; a changed entry, a new one", async () => {
    const { fetch, field } = await refused(() => problem(503, "UNAVAILABLE"));
    expect(await screen.findByText(/^L'enregistrement n'a pas abouti/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    // QA 5: the alert goes with the attempt, the focus is not lost with it.
    expect(document.activeElement).toBe(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(2));
    const [first, second] = puts(fetch) as [Request, Request];
    expect(keyOf(second)).toBe(keyOf(first));
    expect(await bodyOfCall(second)).toEqual(await bodyOfCall(first));
    await screen.findByText(/^L'enregistrement n'a pas abouti/);
    fireEvent.change(field, { target: { value: "75" } });
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(3));
    expect(keyOf(puts(fetch)[2] as Request)).not.toBe(keyOf(first));
  });
});

describe("check rules: accessibility (E10.5c)", () => {
  it("table with a form open: no axe violation", async () => {
    rules = seed();
    open();
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    await expectAccessible();
  });

  it("cards with a form open: no axe violation", async () => {
    narrow();
    rules = seed();
    open();
    await title();
    await screen.findByRole("heading", { level: 2, name: "Intégrité" });
    fireEvent.click(editButton("Données personnelles"));
    await expectAccessible();
  });
});

describe("check rules: after review (E10.5c, QA)", () => {
  const legibilityField = () =>
    screen.getByLabelText<HTMLInputElement>("Qualité minimale du texte reconnu (en %)");
  const box = () => screen.getByRole<HTMLInputElement>("checkbox", { name: "Règle active" });

  it("409 on a rule still switchable: the box takes the state read, the threshold is kept", async () => {
    rules = seed();
    const fetch = open((request) =>
      request.method === "PUT" ? problem(409, "POLICY_NOT_WEAKENABLE") : null,
    );
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.change(legibilityField(), { target: { value: "70" } });
    fireEvent.click(box());
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
    expect(await screen.findByText(/^Votre organisation ne peut pas changer l'état/)).toBeTruthy();
    expect(box().checked).toBe(true);
    expect(legibilityField().value).toBe("70");
  });

  it("412 with another value read: untouched threshold set to it, the change kept", async () => {
    rules = seed({ "quality.legibility": { parameters: { min_quality_score: 0.6 } } });
    let conflict = true;
    const fetch = open((request, path) => {
      if (request.method !== "PUT") return null;
      if (conflict) {
        conflict = false;
        // Someone saved 80 % meanwhile.
        rules = seed({
          "quality.legibility": {
            parameters: { min_quality_score: 0.8 },
            source: "organization",
            version: 2,
          },
        });
        return problem(412, "VERSION_CONFLICT");
      }
      void path;
      return json(rules.find((p) => p.code === "quality.legibility"));
    });
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.click(box());
    fireEvent.click(save());
    expect(await screen.findByText(/^Cette règle a été modifiée en même temps/)).toBeTruthy();
    await waitFor(() => expect(legibilityField().value).toBe("80"));
    expect(box().checked).toBe(false);
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(2));
    expect(await bodyOfCall(puts(fetch)[1] as Request)).toEqual({
      parameters: { min_quality_score: 0.8 },
      is_active: false,
    });
  });

  it("a rule gone from the list read again: the form closes", async () => {
    rules = seed();
    open((request) => {
      if (request.method !== "PUT") return null;
      rules = seed().filter((p) => p.code !== "quality.legibility");
      return problem(412, "VERSION_CONFLICT");
    });
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.click(box());
    fireEvent.click(save());
    await waitFor(() => expect(screen.queryByRole("group")).toBeNull());
    expect(editButton("Sources").getAttribute("aria-disabled")).toBe("false");
  });

  it("a write without answer (network): said, with Réessayer, disabled offline", async () => {
    rules = seed();
    open((request) => {
      if (request.method === "PUT") throw new TypeError("Failed to fetch");
      return null;
    });
    await ready();
    fireEvent.click(editButton("Sources"));
    fireEvent.click(box());
    fireEvent.click(save());
    expect(await screen.findByText(/^L'enregistrement n'a pas abouti/)).toBeTruthy();
    const retry = screen.getByRole("button", { name: "Réessayer" });
    expect(retry.getAttribute("aria-disabled")).toBe("false");
    network(false);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Réessayer" }).getAttribute("aria-disabled")).toBe(
        "true",
      ),
    );
    // The query client follows the window's network events: back online for the next tests.
    network(true);
  });

  it("a read without answer (network): said, with Réessayer", async () => {
    rules = seed();
    let fail = true;
    open(undefined, () => {
      if (fail) throw new TypeError("Failed to fetch");
      return list();
    });
    expect(
      await screen.findByText(/^Les règles n'ont pas pu être chargées/, {}, { timeout: 8000 }),
    ).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    await ready();
  });

  it("409 IDEMPOTENCY_KEY_REUSED: the unexpected refusal", async () => {
    rules = seed();
    open((request) => (request.method === "PUT" ? problem(409, "IDEMPOTENCY_KEY_REUSED") : null));
    await ready();
    fireEvent.click(editButton("Sources"));
    fireEvent.click(box());
    fireEvent.click(save());
    expect(await screen.findByText(/^L'enregistrement a été refusé/)).toBeTruthy();
  });

  it("a second click on « Modifier » closes and keeps the focus there", async () => {
    rules = seed();
    open();
    await ready();
    fireEvent.click(editButton("Sources"));
    expect(screen.getAllByRole("group")).toHaveLength(1);
    fireEvent.click(editButton("Sources"));
    expect(screen.queryByRole("group")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(editButton("Sources")));
  });

  it("Entrée in the threshold saves", async () => {
    rules = seed();
    const fetch = open(
      acceptWith((code) => updated(code, { parameters: { min_quality_score: 0.7 } })),
    );
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.change(legibilityField(), { target: { value: "70" } });
    fireEvent.submit(legibilityField().closest("form") as HTMLFormElement);
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
  });

  it("warns below 1 %, without refusing", async () => {
    rules = seed();
    const fetch = open(
      acceptWith((code) => updated(code, { parameters: { min_quality_score: 0.006 } })),
    );
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.change(legibilityField(), { target: { value: "60" } });
    expect(screen.queryByText(/^Ce seuil est inférieur à 1/)).toBeNull();
    fireEvent.change(legibilityField(), { target: { value: "0,6" } });
    const warning = screen.getByText(/^Ce seuil est inférieur à 1/);
    expect(warning.getAttribute("role")).toBeNull();
    expect(legibilityField().getAttribute("aria-describedby")).toContain(warning.id);
    expect(legibilityField().getAttribute("aria-invalid")).toBe("false");
    fireEvent.click(save());
    await waitFor(() => expect(puts(fetch)).toHaveLength(1));
    expect(await bodyOfCall(puts(fetch)[0] as Request)).toEqual({
      parameters: { min_quality_score: 0.006 },
      is_active: true,
    });
  });

  it("« Annuler » while sending closes; the late answer only sets the list", async () => {
    rules = seed();
    let answer: (response: Response) => void = () => undefined;
    const fetch = open((request) => {
      if (request.method !== "PUT") return null;
      return null;
    });
    const base = fetch.getMockImplementation();
    fetch.mockImplementation((request: Request) => {
      if (request.method !== "PUT") return base?.(request) as Promise<Response>;
      return new Promise<Response>((resolve) => {
        answer = resolve;
      });
    });
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.change(legibilityField(), { target: { value: "70" } });
    fireEvent.click(save());
    await waitFor(() => expect(formStatus().textContent).toBe("Enregistrement en cours…"));
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("group")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(editButton("Lisibilité")));
    const policy = updated("quality.legibility", { parameters: { min_quality_score: 0.7 } });
    rules = rules.map((p) => (p.code === policy.code ? policy : p));
    await act(async () => {
      answer(json(policy));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    await waitFor(() => expect(row("Lisibilité").textContent).toContain("70\u00a0%"));
    expect(screen.queryByRole("group")).toBeNull();
    expect(screen.queryByText(/enregistrée \(version/)).toBeNull();
    expect(document.activeElement).toBe(editButton("Lisibilité"));
    // Nothing holds the next change.
    fireEvent.click(editButton("Sources"));
    fireEvent.click(box());
    expect(save().getAttribute("aria-disabled")).toBe("false");
  });

  it("switching table and cards keeps the entry and does not move the focus", async () => {
    const media = viewport(true);
    rules = seed();
    open();
    await ready();
    fireEvent.click(editButton("Lisibilité"));
    fireEvent.change(legibilityField(), { target: { value: "70" } });
    act(() => {
      (screen.getByRole("button", { name: "Retour à l'accueil" }) as HTMLElement).focus();
    });
    media.change(false);
    await screen.findByRole("heading", { level: 2, name: "Intégrité" });
    expect(legibilityField().value).toBe("70");
    expect(document.activeElement).not.toBe(legibilityField());
  });
});
