// E10.5a: the publication screen, request part (scope, presentation, declaration, actions).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { DOC } from "../documentsFixtures";
import { problem } from "../importsFixtures";
import {
  expectAccessible,
  fakeClient,
  hold,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "../support";
import { publicationApi, REQ, request } from "./fixtures";

resetBetweenTests();

const NEW = `/documents/${DOC}/publication`;
const EXISTING = `${NEW}?request=${REQ}`;

function open(path: string, answer: Parameters<typeof publicationApi>[0] = () => null) {
  const fetch = serve(publicationApi(answer));
  window.history.replaceState(null, "", path);
  renderApp(fakeClient(signedIn()), path);
  return fetch;
}

const calls = (fetch: ReturnType<typeof serve>, method: string, end: string) =>
  fetch.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === method && new URL(r.url).pathname.endsWith(end));

const authorizeButton = () => screen.findByRole("button", { name: "Autoriser la publication" });

const RETRY_LABEL = "Réessayer";
const LOST =
  "L'action n'a pas abouti. Vérifiez votre connexion, puis réessayez : votre saisie est conservée.";
const awaiting = (patch: Parameters<typeof request>[0] = {}) =>
  request({
    state: "awaiting_authorization",
    license: "CC-BY-4.0",
    can: { update: false, submit: false, cancel: true, authorize: true, recheck: false },
    ...patch,
  });

/** The network goes (or comes back), as the browser says it. */
function network(online: boolean) {
  vi.stubGlobal("navigator", { ...navigator, onLine: online });
  act(() => {
    window.dispatchEvent(new Event(online ? "online" : "offline"));
  });
}

/** Lets a paused write resume, if one was queued. */
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

const writes = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.filter(([r]) => r.method !== "GET");

/** Title, licence and declaration of a new request, then the authorize dialog confirmed. */
async function authorizeNew() {
  fireEvent.change(await screen.findByLabelText(/^Titre public/), {
    target: { value: "Carnets" },
  });
  fireEvent.change(screen.getByLabelText(/^Licence/), { target: { value: "CC-BY-4.0" } });
  fireEvent.click(screen.getByLabelText("J'ai lu la déclaration et je l'accepte."));
  fireEvent.click(await authorizeButton());
  const dialog = within(await screen.findByRole("alertdialog"));
  fireEvent.click(dialog.getByRole("button", { name: "Autoriser" }));
  return dialog;
}

describe("publication screen (E10.5a)", () => {
  it("new request: nothing is created on opening; Autoriser waits for a licence and the declaration", async () => {
    const fetch = open(NEW);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Publier « Mouyondzi »" }),
    ).toBeTruthy();
    const authorize = await authorizeButton();
    expect(authorize.getAttribute("aria-disabled")).toBe("true");
    expect(authorize.hasAttribute("disabled")).toBe(false);
    const hint = document.getElementById(authorize.getAttribute("aria-describedby") ?? "");
    expect(hint?.textContent).toBe(
      "Cochez la déclaration et choisissez une licence pour continuer.",
    );
    // Its click leads to what is missing, and sends nothing.
    fireEvent.click(authorize);
    expect(document.activeElement).toBe(screen.getByLabelText(/^Licence/));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(fetch.mock.calls.some(([r]) => r.method !== "GET")).toBe(false);
    expect(screen.getByRole("button", { name: "Enregistrer sans autoriser" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Abandonner la demande" })).toBeNull();
    await expectAccessible();
  });

  it("keeps its title and its request when reading the document or its pages again fails", async () => {
    const fetch = open(NEW);
    const title = await screen.findByLabelText<HTMLInputElement>(/^Titre public/);
    fireEvent.change(title, { target: { value: "Carnets" } });
    fetch.mockClear();
    fetch.mockImplementation(() => Promise.resolve(problem(404, "NOT_FOUND")));
    network(false);
    network(true);
    await screen.findByRole("alert");
    await waitFor(() => expect(calls(fetch, "GET", "/pages")).not.toHaveLength(0));
    await settle();
    expect(screen.getAllByRole("heading", { level: 1 }).map((h) => h.textContent)).toEqual([
      "Publier « Mouyondzi »",
    ]);
    expect(title.isConnected && title.value).toBe("Carnets");
  });

  it("new request: save, submit, then authorize, each with its own key", async () => {
    let state = "draft";
    const fetch = open(NEW, (req, path) => {
      if (path === "/api/v1/publication-requests" && req.method === "POST") {
        return json(request({ license: "CC-BY-4.0" }), 201, { ETag: '"r1"' });
      }
      if (path.endsWith("/submit")) {
        state = "awaiting_authorization";
        return json(
          request({
            state,
            license: "CC-BY-4.0",
            can: { update: false, submit: false, cancel: true, authorize: true, recheck: false },
          }),
          200,
          { ETag: '"r2"' },
        );
      }
      if (path.endsWith("/authorize")) {
        state = "checking";
        return json({ id: REQ, state, check_run_id: REQ }, 202);
      }
      if (path === `/api/v1/publication-requests/${REQ}`) {
        return json(request({ state, license: "CC-BY-4.0" }), 200, { ETag: '"r3"' });
      }
      return null;
    });
    fireEvent.change(await screen.findByLabelText(/^Titre public/), {
      target: { value: "Carnets" },
    });
    fireEvent.change(screen.getByLabelText(/^Licence/), { target: { value: "CC-BY-4.0" } });
    fireEvent.click(screen.getByLabelText("J'ai lu la déclaration et je l'accepte."));
    fireEvent.click(await authorizeButton());
    const dialog = within(await screen.findByRole("alertdialog"));
    expect(dialog.getByText("Version 2026-11, acceptée")).toBeTruthy();
    // Nothing counted yet: the recap does not say "0".
    expect(
      dialog.getByText("Le résumé est calculé par la plateforme à l'enregistrement."),
    ).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Autoriser" }));

    expect(
      await screen.findByText("Contrôles en cours, cela peut durer quelques minutes."),
    ).toBeTruthy();
    const [create] = calls(fetch, "POST", "/publication-requests");
    const body = (await create?.clone().json()) as Record<string, unknown>;
    expect(body).toMatchObject({
      document_id: DOC,
      scope: [{ type: "document", excluded: false }],
      public_title: "Carnets",
      license: "CC-BY-4.0",
    });
    const [submit] = calls(fetch, "POST", "/submit");
    const [authorize] = calls(fetch, "POST", "/authorize");
    expect(await authorize?.clone().json()).toEqual({
      declaration_version: "2026-11",
      declaration_accepted: true,
    });
    const keys = [create, submit, authorize].map((r) => r?.headers.get("Idempotency-Key"));
    expect(new Set(keys).size).toBe(3);
  });

  it("draft: the actions follow `can`; awaiting without the right: no Autoriser", async () => {
    open(EXISTING, (_req, path) =>
      path === `/api/v1/publication-requests/${REQ}`
        ? json(request(), 200, { ETag: '"r1"' })
        : null,
    );
    expect(await authorizeButton()).toBeTruthy();
    expect(screen.getByRole("button", { name: "Enregistrer sans autoriser" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Abandonner la demande" })).toBeTruthy();
    expect(screen.getByText("En préparation")).toBeTruthy();
  });

  it("awaiting authorization without the right: says who may, offers no Autoriser", async () => {
    open(EXISTING, (_req, path) =>
      path === `/api/v1/publication-requests/${REQ}`
        ? json(
            request({
              state: "awaiting_authorization",
              license: "CC-BY-4.0",
              can: { update: false, submit: false, cancel: true, authorize: false, recheck: false },
            }),
            200,
            { ETag: '"r1"' },
          )
        : null,
    );
    expect(await screen.findByText("Réservé à l'auteur ou à un administrateur.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Autoriser la publication" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Enregistrer sans autoriser" })).toBeNull();
    // Scope and presentation are read only.
    expect(screen.queryByLabelText(/^Titre public/)).toBeNull();
    await expectAccessible();
  });

  it("412 on save: the conflict is said, the input kept, the request reloaded on demand", async () => {
    const fetch = open(EXISTING, (req, path) => {
      if (path !== `/api/v1/publication-requests/${REQ}`) return null;
      if (req.method === "PATCH") return problem(412, "VERSION_CONFLICT");
      return json(request(), 200, { ETag: '"r1"' });
    });
    const title = await screen.findByLabelText(/^Titre public/);
    fireEvent.change(title, { target: { value: "Carnets du fleuve" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer sans autoriser" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Cette demande a changé depuis que vous l'avez ouverte.");
    expect(calls(fetch, "PATCH", REQ)[0]?.headers.get("If-Match")).toBe('"r1"');
    expect((screen.getByLabelText(/^Titre public/) as HTMLInputElement).value).toBe(
      "Carnets du fleuve",
    );
    const reads = calls(fetch, "GET", REQ).length;
    fireEvent.click(within(alert).getByRole("button", { name: "Recharger la demande" }));
    await waitFor(() => expect(calls(fetch, "GET", REQ).length).toBe(reads + 1));
    await waitFor(() =>
      expect((screen.getByLabelText(/^Titre public/) as HTMLInputElement).value).toBe("Carnets"),
    );
  });

  it("422 RIGHTS_REQUIRED: said and focused, the request now awaiting authorization", async () => {
    open(EXISTING, (req, path) => {
      if (path.endsWith("/authorize")) return problem(422, "RIGHTS_REQUIRED");
      if (path.endsWith("/submit")) {
        return json(
          request({
            state: "awaiting_authorization",
            license: "CC-BY-4.0",
            can: { update: false, submit: false, cancel: true, authorize: true, recheck: false },
          }),
          200,
          { ETag: '"r2"' },
        );
      }
      if (path === `/api/v1/publication-requests/${REQ}` && req.method === "GET") {
        return json(request({ license: "CC-BY-4.0" }), 200, { ETag: '"r1"' });
      }
      return null;
    });
    fireEvent.click(await screen.findByLabelText("J'ai lu la déclaration et je l'accepte."));
    fireEvent.click(await authorizeButton());
    const dialog = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Autoriser" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "Choisissez la licence ou les droits de diffusion pour pouvoir autoriser.",
    );
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect(screen.getByText("En attente d'autorisation")).toBeTruthy();
  });

  it("422 VALIDATION_ERROR: the field named says it and takes the focus", async () => {
    open(NEW, (req, path) =>
      path === "/api/v1/publication-requests" && req.method === "POST"
        ? problem(422, "VALIDATION_ERROR", {
            errors: [{ field: "public_title", code: "REQUIRED" }],
          })
        : null,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Enregistrer sans autoriser" }));
    expect(await screen.findByText("Saisissez le titre public.")).toBeTruthy();
    const title = screen.getByLabelText(/^Titre public/);
    expect(title.getAttribute("aria-invalid")).toBe("true");
    await waitFor(() => expect(document.activeElement).toBe(title));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("an unknown request is not found, without saying more", async () => {
    open(EXISTING, () => problem(404, "NOT_FOUND"));
    expect(
      await screen.findByText(
        "Cette demande est introuvable. Elle n'existe pas, ou vous n'y avez pas accès.",
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });
});

describe("publication screen: writes and the network (E10.5a, QA)", () => {
  it("B1: an authorization confirmed offline is not sent, nor sent when the network comes back", async () => {
    const fetch = open(EXISTING, (req, path) =>
      path === `/api/v1/publication-requests/${REQ}` && req.method === "GET"
        ? json(request({ license: "CC-BY-4.0" }), 200, { ETag: '"r1"' })
        : null,
    );
    fireEvent.click(await screen.findByLabelText("J'ai lu la déclaration et je l'accepte."));
    fireEvent.click(await authorizeButton());
    const dialog = within(await screen.findByRole("alertdialog"));
    network(false);
    const confirm = dialog.getByRole("button", { name: "Autoriser" });
    await waitFor(() => expect(confirm.getAttribute("aria-disabled")).toBe("true"));
    expect(
      document.getElementById(confirm.getAttribute("aria-describedby") ?? "")?.textContent,
    ).toMatch(/hors connexion/);
    fireEvent.click(confirm);
    await settle();
    network(true);
    await settle();
    expect(writes(fetch)).toHaveLength(0);
  });

  it("B1: a cancel confirmed offline is not sent, nor sent when the network comes back", async () => {
    const fetch = open(EXISTING, (req, path) =>
      path === `/api/v1/publication-requests/${REQ}` && req.method === "GET"
        ? json(request(), 200, { ETag: '"r1"' })
        : null,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Abandonner la demande" }));
    const dialog = within(await screen.findByRole("alertdialog"));
    network(false);
    fireEvent.click(dialog.getByRole("button", { name: "Abandonner la demande" }));
    await settle();
    network(true);
    await settle();
    expect(writes(fetch)).toHaveLength(0);
  });

  it("B2: Enregistrer offline sends nothing, then or later; a double click sends once", async () => {
    const fetch = open(NEW, (req, path) =>
      path === "/api/v1/publication-requests" && req.method === "POST"
        ? json(request(), 201, { ETag: '"r1"' })
        : null,
    );
    const saveButton = await screen.findByRole("button", { name: "Enregistrer sans autoriser" });
    network(false);
    await waitFor(() => expect(saveButton.getAttribute("aria-disabled")).toBe("true"));
    fireEvent.click(saveButton);
    await settle();
    network(true);
    await settle();
    expect(writes(fetch)).toHaveLength(0);

    hold(fetch, "POST");
    fireEvent.click(saveButton);
    fireEvent.click(saveButton);
    await settle();
    expect(calls(fetch, "POST", "/publication-requests")).toHaveLength(1);
  });

  it("B3: created, then submit lost: said in the dialog; Réessayer submits without creating again", async () => {
    let submits = 0;
    let authorized = false;
    const fetch = open(NEW, (req, path) => {
      if (path === "/api/v1/publication-requests" && req.method === "POST") {
        return json(request({ license: "CC-BY-4.0" }), 201, { ETag: '"r1"' });
      }
      if (path.endsWith("/submit")) {
        submits += 1;
        if (submits === 1) throw new TypeError("Failed to fetch");
        return json(awaiting(), 200, { ETag: '"r2"' });
      }
      if (path.endsWith("/authorize")) {
        authorized = true;
        return json({ id: REQ, state: "checking" }, 202);
      }
      if (path === `/api/v1/publication-requests/${REQ}`) {
        if (authorized) return json(awaiting({ state: "checking" }), 200, { ETag: '"r3"' });
        return json(submits > 1 ? awaiting() : request({ license: "CC-BY-4.0" }), 200, {
          ETag: '"r1"',
        });
      }
      return null;
    });
    const dialog = await authorizeNew();
    const alert = await dialog.findByRole("alert");
    expect(alert.textContent).toContain(LOST);
    expect(
      (screen.getByLabelText("J'ai lu la déclaration et je l'accepte.") as HTMLInputElement)
        .checked,
    ).toBe(true);
    fireEvent.click(within(alert).getByRole("button", { name: RETRY_LABEL }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(calls(fetch, "POST", "/publication-requests")).toHaveLength(1);
    const sent = calls(fetch, "POST", "/submit");
    expect(sent).toHaveLength(2);
    expect(sent[1]?.headers.get("Idempotency-Key")).toBe(sent[0]?.headers.get("Idempotency-Key"));
    expect(calls(fetch, "POST", "/authorize")).toHaveLength(1);
    // The state takes the focus the dialog gives back: its opener is gone.
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Contrôles en cours"));
  });

  it("B3: submitted, then authorize lost: Réessayer only authorizes, with the same key", async () => {
    let authorizations = 0;
    const fetch = open(NEW, (req, path) => {
      if (path === "/api/v1/publication-requests" && req.method === "POST") {
        return json(request({ license: "CC-BY-4.0" }), 201, { ETag: '"r1"' });
      }
      if (path.endsWith("/submit")) return json(awaiting(), 200, { ETag: '"r2"' });
      if (path.endsWith("/authorize")) {
        authorizations += 1;
        if (authorizations === 1) throw new TypeError("Failed to fetch");
        return json({ id: REQ, state: "checking" }, 202);
      }
      if (path === `/api/v1/publication-requests/${REQ}`) {
        const state = authorizations > 1 ? "checking" : "awaiting_authorization";
        return json(awaiting({ state }), 200, { ETag: '"r3"' });
      }
      return null;
    });
    const dialog = await authorizeNew();
    const alert = await dialog.findByRole("alert");
    expect(alert.textContent).toContain(LOST);
    fireEvent.click(within(alert).getByRole("button", { name: RETRY_LABEL }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(calls(fetch, "POST", "/publication-requests")).toHaveLength(1);
    expect(calls(fetch, "POST", "/submit")).toHaveLength(1);
    const sent = calls(fetch, "POST", "/authorize");
    expect(sent).toHaveLength(2);
    expect(sent[1]?.headers.get("Idempotency-Key")).toBe(sent[0]?.headers.get("Idempotency-Key"));
  });

  it("403 MFA_REQUIRED while authorizing: the dialog gives way to the second-factor banner", async () => {
    open(EXISTING, (req, path) => {
      if (path.endsWith("/submit")) return json(awaiting(), 200, { ETag: '"r2"' });
      if (path.endsWith("/authorize")) return problem(403, "MFA_REQUIRED");
      if (path === `/api/v1/publication-requests/${REQ}` && req.method === "GET") {
        return json(request({ license: "CC-BY-4.0" }), 200, { ETag: '"r1"' });
      }
      return null;
    });
    fireEvent.click(await screen.findByLabelText("J'ai lu la déclaration et je l'accepte."));
    fireEvent.click(await authorizeButton());
    const dialog = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Autoriser" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() =>
      expect(document.activeElement?.textContent).toBe("Se reconnecter avec un second facteur"),
    );
  });

  it("a refusal it cannot name (428) is not taken for a lost connection", async () => {
    open(EXISTING, (req, path) => {
      if (path !== `/api/v1/publication-requests/${REQ}`) return null;
      if (req.method === "PATCH") return problem(428, "PRECONDITION_REQUIRED");
      return json(request(), 200, { ETag: '"r1"' });
    });
    fireEvent.change(await screen.findByLabelText(/^Titre public/), {
      target: { value: "Carnets du fleuve" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer sans autoriser" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toContain("Vérifiez votre connexion");
    expect(within(alert).queryByRole("button", { name: RETRY_LABEL })).toBeNull();
  });

  it("a page withdrawn since: the scope error is said and takes the focus", async () => {
    open(EXISTING, (_req, path) =>
      path === `/api/v1/publication-requests/${REQ}`
        ? json(
            request({ resolved_scope: null, scope_error: { code: "SCOPE_NOT_ARCHIVED" } }),
            200,
            { ETag: '"r1"' },
          )
        : null,
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(
      "Une page choisie n'est plus archivée. Retirez-la de la sélection, puis enregistrez.",
    );
    await waitFor(() => expect(document.activeElement).toBe(alert));
  });

  it("cancelled: the state takes the focus the gone button had", async () => {
    open(EXISTING, (req, path) => {
      if (path.endsWith("/cancel")) return json(request({ state: "cancelled" }), 200);
      if (path === `/api/v1/publication-requests/${REQ}` && req.method === "GET") {
        return json(request(), 200, { ETag: '"r1"' });
      }
      return null;
    });
    fireEvent.click(await screen.findByRole("button", { name: "Abandonner la demande" }));
    const dialog = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Abandonner la demande" }));
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Abandonnée"));
  });
});

describe("publication screen: a cached copy read again (E10.5a, QA 2)", () => {
  /** v1 on the first read; then whatever `next` gives (v2, possibly held). */
  function twoVersions(next: () => Promise<Response>) {
    let reads = 0;
    const fetch = open(EXISTING, (req, path) => {
      if (path === "/api/v1/publication-requests" && req.method === "GET") {
        return json({ items: [request()], next_cursor: null });
      }
      if (path !== `/api/v1/publication-requests/${REQ}`) return null;
      if (req.method === "PATCH") return json(request(), 200, { ETag: '"v3"' });
      reads += 1;
      return reads === 1
        ? json(request({ public_title: "Ancien titre" }), 200, { ETag: '"v1"' })
        : null;
    });
    const answer = fetch.getMockImplementation();
    fetch.mockImplementation((r: Request) =>
      r.method === "GET" &&
      new URL(r.url).pathname === `/api/v1/publication-requests/${REQ}` &&
      reads >= 1
        ? next()
        : (answer?.(r) as Promise<Response>),
    );
    return fetch;
  }
  const v2 = () =>
    json(request({ public_title: "Titre changé ailleurs", license: "CC-BY-4.0" }), 200, {
      ETag: '"v2"',
    });
  const title = () => screen.getByLabelText(/^Titre public/) as HTMLInputElement;

  /** Back to the document, then to the request again while its copy is cached. */
  async function reopen() {
    expect((await screen.findByLabelText<HTMLInputElement>(/^Titre public/)).value).toBe(
      "Ancien titre",
    );
    fireEvent.click(screen.getByRole("link", { name: /Retour au document/ }));
    fireEvent.click(await screen.findByRole("link", { name: "Voir la demande de publication" }));
    await screen.findByLabelText(/^Titre public/);
  }

  it("an untouched form follows the version read again, and presents its ETag", async () => {
    const fetch = twoVersions(() => Promise.resolve(v2()));
    await reopen();
    await waitFor(() => expect(title().value).toBe("Titre changé ailleurs"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer sans autoriser" }));
    await waitFor(() => expect(calls(fetch, "PATCH", REQ)).toHaveLength(1));
    const patch = calls(fetch, "PATCH", REQ)[0];
    expect(patch?.headers.get("If-Match")).toBe('"v2"');
    expect(((await patch?.json()) as { public_title: string }).public_title).toBe(
      "Titre changé ailleurs",
    );
  });

  it("an input made on the cached copy keeps its ETag: the server can refuse it (412)", async () => {
    let release: (response: Response) => void = () => undefined;
    const fetch = twoVersions(
      () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    );
    await reopen();
    expect(title().value).toBe("Ancien titre");
    fireEvent.change(title(), { target: { value: "Ancien titre bis" } });
    const reads = calls(fetch, "GET", REQ).length;
    await act(async () => {
      release(v2());
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(calls(fetch, "GET", REQ).length).toBe(reads);
    expect(title().value).toBe("Ancien titre bis");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer sans autoriser" }));
    await waitFor(() => expect(calls(fetch, "PATCH", REQ)).toHaveLength(1));
    expect(calls(fetch, "PATCH", REQ)[0]?.headers.get("If-Match")).toBe('"v1"');
  });
});

describe("publication screen: cancel offline (E10.5a, QA 2)", () => {
  it("the confirmation says why it cannot be done and the dialog stays open", async () => {
    const fetch = open(EXISTING, (req, path) =>
      path === `/api/v1/publication-requests/${REQ}` && req.method === "GET"
        ? json(request(), 200, { ETag: '"r1"' })
        : null,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Abandonner la demande" }));
    const dialog = within(await screen.findByRole("alertdialog"));
    network(false);
    const confirm = dialog.getByRole("button", { name: "Abandonner la demande" });
    expect(confirm.getAttribute("aria-disabled")).toBe("true");
    const reason = document.getElementById(confirm.getAttribute("aria-describedby") ?? "");
    expect(reason?.textContent).toBe(
      "Vous êtes hors connexion. Vous pouvez relire cette demande, mais pas la modifier ni l'autoriser.",
    );
    fireEvent.click(confirm);
    await settle();
    expect(screen.getByRole("alertdialog")).toBeTruthy();
    expect(writes(fetch)).toHaveLength(0);
    await expectAccessible();
    // The network is global to the query client: back for the next tests.
    network(true);
  });
});

describe("entry from the document screen (E10.5a)", () => {
  it("no request yet: prepares one", async () => {
    open(`/documents/${DOC}`, (_req, path) =>
      path === "/api/v1/publication-requests" ? json({ items: [], next_cursor: null }) : null,
    );
    expect(await screen.findByText(/Ce document n'est pas publié\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Préparer une publication" })).toBeTruthy();
  });

  it("a request under way: its state and the way to it", async () => {
    open(`/documents/${DOC}`, (_req, path) =>
      path === "/api/v1/publication-requests"
        ? json({ items: [{ ...request(), state: "checking" }], next_cursor: null })
        : null,
    );
    const link = await screen.findByRole("link", { name: "Voir la demande de publication" });
    expect(link.getAttribute("href")).toBe(`/documents/${DOC}/publication?request=${REQ}`);
    expect(screen.getByText("Contrôles en cours")).toBeTruthy();
  });
});
