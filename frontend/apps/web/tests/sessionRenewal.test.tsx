// A network cut must not close the screen (E14.1): the real library, a faked network.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { User } from "oidc-client-ts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createAuthClient } from "../src/auth/AuthProvider";
import { oidcConfig } from "../src/auth/config";
import { document, documentsApi, ETAG, openDocuments } from "./documentsFixtures";
import { json, renderApp, resetBetweenTests, signedIn } from "./support";

resetBetweenTests();
// Only the timers: `shouldAdvanceTime` keeps the waits of the screen working.
beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const cut = () => Promise.reject<Response>(new TypeError("Failed to fetch"));
// As Keycloak answers: `application/json`, not the problem type of our API.
const oauthError = (error: string, status: number) => () =>
  Promise.resolve(json({ error }, status, { "content-type": "application/json" }));
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const EXPIRED = "Votre session a expiré. Reconnectez-vous pour continuer.";

/** The application signed in with `token-0`; each renewal gives `token-1`, `token-2`… */
async function open() {
  let issued = 0;
  const issue = () =>
    Promise.resolve(
      json({
        access_token: `token-${++issued}`,
        refresh_token: `refresh-${issued}`,
        token_type: "Bearer",
        expires_in: 300,
      }),
    );
  const network = {
    identity: vi.fn<() => Promise<Response>>(issue),
    issue,
    /** The API accepts this token only; null: any. */
    accepted: null as string | null,
    sent: [] as Request[],
  };
  const api = documentsApi((request) =>
    request.method === "PATCH" || request.method === "POST"
      ? json(document, 200, { ETag: ETAG })
      : null,
  );
  vi.stubGlobal("fetch", (input: Request | string) => {
    if (typeof input === "string") {
      // Asked before the sign-out, whatever becomes of the renewal.
      return input.includes("/.well-known/") ? Promise.resolve(json({})) : network.identity();
    }
    network.sent.push(input);
    const token = input.headers.get("Authorization")?.replace("Bearer ", "");
    return Promise.resolve(
      network.accepted === null || token === network.accepted
        ? api(input)
        : json({ status: 401, code: "UNAUTHENTICATED" }, 401),
    );
  });
  const client = createAuthClient(
    oidcConfig({ protocol: "https:", host: "app.test", origin: "https://app.test" }),
  );
  await client.storeUser(
    new User({ ...signedIn(), access_token: "token-0", refresh_token: "refresh-0" }),
  );
  const view = renderApp(client);
  await openDocuments();
  await screen.findByRole("link", { name: "Mouyondzi" });
  return { network, client, view };
}

async function typeTitle() {
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Modifier le document" }));
  const form = await screen.findByRole("form", { name: "Modifier le document" });
  const title = within(form).getByRole<HTMLInputElement>("textbox", { name: "Titre" });
  fireEvent.change(title, { target: { value: "Saisie en cours" } });
  return { title, save: within(form).getByRole("button", { name: "Enregistrer" }) };
}

const create = async (title: string) => {
  fireEvent.click(await screen.findByRole("button", { name: "Nouveau document" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Titre" }), { target: { value: title } });
  fireEvent.click(screen.getByRole("button", { name: "Créer le document" }));
};
const tokenOf = (request?: Request) => request?.headers.get("Authorization");

describe("renewal of the session", () => {
  it.each([
    ["a cut network", cut],
    ["a proxy page", () => Promise.resolve(new Response("<html>", { status: 502 }))],
    ["an identity service in error", oauthError("unknown_error", 500)],
  ])("keeps the screen and what is typed through %s", async (_, failure) => {
    const { network } = await open();
    const { title, save } = await typeTitle();
    const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    act(() => void window.dispatchEvent(new Event("offline")));
    network.identity.mockImplementation(failure);
    await pass(400_000);
    expect(network.identity).toHaveBeenCalledTimes(1);
    expect(title.isConnected && title.value).toBe("Saisie en cours");
    expect(screen.queryByText(EXPIRED)).toBeNull();

    // Back online before the identity service is: the refresh of the profile fails too.
    onLine.mockReturnValue(true);
    act(() => void window.dispatchEvent(new Event("online")));
    await pass(3_000);
    expect(title.isConnected && title.value).toBe("Saisie en cours");

    network.identity.mockImplementation(network.issue);
    network.accepted = "token-1";
    await pass(60_000);
    fireEvent.click(save);
    await waitFor(() =>
      expect(tokenOf(network.sent.find((r) => r.method === "PATCH"))).toBe("Bearer token-1"),
    );
    expect(screen.queryByText(EXPIRED)).toBeNull();
  });

  it("closes the session when the identity service refuses", async () => {
    const { network } = await open();
    network.identity.mockImplementation(oauthError("invalid_grant", 400));
    await pass(250_000);
    expect((await screen.findByRole("alert")).textContent).toBe(EXPIRED);
    await pass(300_000);
    expect(network.identity).toHaveBeenCalledTimes(1);
  });

  it("sends a refused write once more, with a new token and the same key", async () => {
    const { network } = await open();
    network.accepted = "token-1";
    await create("Mouyondzi");
    expect(await screen.findByRole("heading", { name: "Mouyondzi" })).toBeTruthy();
    const posts = network.sent.filter((r) => r.method === "POST");
    expect(posts.map(tokenOf)).toEqual(["Bearer token-0", "Bearer token-1"]);
    const [first, second] = posts.map((r) => r.headers.get("Idempotency-Key"));
    expect(first).toBeTruthy();
    expect(second).toBe(first);
    expect(await posts[1]?.json()).toMatchObject({ title: "Mouyondzi" });
    expect(network.identity).toHaveBeenCalledTimes(1);
  });

  it("closes the session on a second refusal, without looping", async () => {
    const { network } = await open();
    network.accepted = "none";
    await create("Mouyondzi");
    expect((await screen.findByRole("alert")).textContent).toBe(EXPIRED);
    expect(network.sent.filter((r) => r.method === "POST")).toHaveLength(2);
    expect(network.identity).toHaveBeenCalledTimes(1);
  });

  it("renews once for the requests of a device that wakes up", async () => {
    const { network } = await open();
    // Asleep: the clock moves, no timer runs.
    vi.setSystemTime(Date.now() + 600_000);
    network.accepted = "token-1";
    network.sent.length = 0;
    fireEvent.click(screen.getByRole("link", { name: "Mouyondzi" }));
    await waitFor(() => expect(network.sent.length).toBeGreaterThan(1));
    expect(new Set(network.sent.map(tokenOf))).toEqual(new Set(["Bearer token-1"]));
    expect(network.identity).toHaveBeenCalledTimes(1);
  });

  it("stays signed out when a renewal ends after the sign-out", async () => {
    const { network, client } = await open();
    let answer: () => void = () => undefined;
    network.identity.mockImplementation(
      () => new Promise((resolve) => (answer = () => void network.issue().then(resolve))),
    );
    await pass(250_000);
    expect(network.identity).toHaveBeenCalledTimes(1);
    vi.spyOn(client, "signoutRedirect").mockImplementation(() => client.removeUser());
    fireEvent.click(screen.getByRole("button", { name: "Se déconnecter" }));
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeTruthy();
    answer();
    await pass(1_000);
    expect(screen.getByRole("button", { name: "Se connecter" })).toBeTruthy();
    expect(screen.queryByText(EXPIRED)).toBeNull();
    expect(await client.getUser()).toBeNull();
  });

  it("tries less and less often, and no more once unmounted", async () => {
    const { network, view } = await open();
    network.identity.mockImplementation(cut);
    await pass(240_000);
    const before = network.identity.mock.calls.length;
    expect(before).toBeGreaterThan(0);
    await pass(600_000);
    // At most one try a minute, after the first ones.
    expect(network.identity.mock.calls.length - before).toBeLessThan(15);
    expect(network.identity.mock.calls.length - before).toBeGreaterThan(8);
    view.unmount();
    const last = network.identity.mock.calls.length;
    window.dispatchEvent(new Event("online"));
    await pass(300_000);
    expect(network.identity).toHaveBeenCalledTimes(last);
  });
});
