// Opening the application without the network or the identity service (E14.1b).
import { act, configure, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createAuthClient } from "../src/auth/AuthProvider";
import { oidcConfig } from "../src/auth/config";
import { documentsApi } from "./documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  setNetwork,
  signedIn,
} from "./support";

resetBetweenTests();
afterEach(() => {
  // TanStack Query remembers the last event from one test to the next.
  setNetwork(true);
  configure({ reactStrictMode: false });
  window.sessionStorage.clear();
  vi.useRealTimers();
});

const OFFLINE = "Pas de réseau";
const UNREACHABLE = "Connexion impossible pour l'instant";
const STILL_UNREACHABLE = "Le service de connexion ne répond toujours pas.";
const FROM = "/documents?q=port";
const REFUSED = "La connexion n'a pas abouti. Vous pouvez réessayer.";
const button = (name: string) => screen.getByRole("button", { name });
const title = (name: string) => screen.findByRole("heading", { level: 1, name });
const alert = async () => (await screen.findByRole("alert")).textContent;

function open({ online = true, reachable = true } = {}) {
  setNetwork(online);
  const client = fakeClient(null);
  vi.mocked(client.reachable).mockResolvedValue(reachable);
  renderApp(client);
  return client;
}

describe("the sign-in screen", () => {
  it("says that there is no network, and stays when it is still missing", async () => {
    const client = open({ online: false, reachable: false });
    await title(OFFLINE);
    await waitFor(() => expect(document.title).toBe("Pas de réseau · Kimoko"));
    expect(screen.getByText(/^Kimoko a besoin du réseau pour ouvrir votre session/)).toBeTruthy();
    expect(screen.getByText(/^Vous reviendrez à l'écran demandé/)).toBeTruthy();
    expect(client.reachable).not.toHaveBeenCalled();
    await expectAccessible();
    button("Réessayer").focus();
    fireEvent.click(button("Réessayer"));
    expect(await alert()).toBe("Toujours pas de réseau.");
    expect(document.activeElement).toBe(button("Réessayer"));
    expect(client.signinRedirect).not.toHaveBeenCalled();
    await expectAccessible();
    // The browser may be wrong about the network: the answer of the service decides.
    vi.mocked(client.reachable).mockResolvedValue(true);
    fireEvent.click(button("Réessayer"));
    await waitFor(() => expect(client.signinRedirect).toHaveBeenCalledOnce());
  });

  it("announces that the network is back without moving the focus", async () => {
    const client = open({ online: false });
    await title(OFFLINE);
    const status = screen.getByRole("status");
    expect(status.textContent).toBe("");
    button("Réessayer").focus();
    setNetwork(true);
    expect(status.isConnected && status.textContent).toBe("Le réseau est revenu.");
    await title("Kimoko");
    await waitFor(() => expect(document.title).toBe("Kimoko"));
    expect(document.activeElement).toBe(button("Se connecter"));
    await expectAccessible();
    fireEvent.click(button("Se connecter"));
    await waitFor(() => expect(client.signinRedirect).toHaveBeenCalledOnce());
  });

  it("does not leave for a service that does not answer, then does", async () => {
    const client = open({ reachable: false });
    fireEvent.click(await screen.findByRole("button", { name: "Se connecter" }));
    const heading = await title(UNREACHABLE);
    await waitFor(() => expect(document.activeElement).toBe(heading));
    expect(screen.queryByRole("alert")).toBeNull();
    await expectAccessible();
    fireEvent.click(button("Réessayer"));
    expect(await alert()).toBe(STILL_UNREACHABLE);
    expect(client.signinRedirect).not.toHaveBeenCalled();
    vi.mocked(client.reachable).mockResolvedValue(true);
    fireEvent.click(button("Réessayer"));
    await waitFor(() => expect(client.signinRedirect).toHaveBeenCalledOnce());
    setNetwork(false);
    await title(OFFLINE);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks once for a double click", async () => {
    const client = open();
    let answer: (reachable: boolean) => void = () => undefined;
    vi.mocked(client.reachable).mockReturnValue(new Promise((resolve) => (answer = resolve)));
    const signIn = await screen.findByRole("button", { name: "Se connecter" });
    fireEvent.click(signIn);
    expect(signIn.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(signIn);
    await act(async () => answer(true));
    expect(client.reachable).toHaveBeenCalledOnce();
    expect(client.signinRedirect).toHaveBeenCalledOnce();
  });
});

// The real library from here, against a faked identity service.
type Answer = (url: string, init: RequestInit) => Promise<Response>;
const cut: Answer = () => Promise.reject(new TypeError("Failed to fetch"));
const silent: Answer = (_, init) =>
  new Promise((_resolve, reject) => {
    init.signal?.addEventListener("abort", () => reject(new DOMException("", "AbortError")));
  });
/** Without a body, no content type either: as a proxy answers. */
const status = (code: number, body?: string, type = "text/html") => {
  const headers: Record<string, string> = body ? { "content-type": type } : {};
  return () => Promise.resolve(new Response(body ?? "", { status: code, headers }));
};
const oauth = (error: string, code: number) =>
  status(code, JSON.stringify({ error }), "application/json");

function realClient(answer: Answer) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const network = vi.fn(answer);
  vi.stubGlobal("fetch", network);
  const config = oidcConfig(new URL("https://app.test"));
  return { network, config, client: createAuthClient(config) };
}
const timeLimit = () => act(() => vi.advanceTimersByTimeAsync(10_000));

it.each<[string, Answer, boolean]>([
  ["an answer", status(200, "{}", "application/json"), true],
  ["the 502 of a proxy", status(502, "<html>"), false],
  ["a cut network", cut, false],
  ["a silence of 10 seconds", silent, false],
])("takes %s for what it is before leaving", async (_, answer, expected) => {
  const { network, client } = realClient(answer);
  const asked = client.reachable();
  await timeLimit();
  expect(await asked).toBe(expected);
  const [url, init] = network.mock.calls[0] ?? [];
  expect(url).toBe("https://auth.test/realms/kimoko/.well-known/openid-configuration");
  expect(init).toMatchObject({ cache: "no-store", credentials: "omit" });
  expect(init?.mode).toBeUndefined();
});

describe("a return from the sign-in that fails", () => {
  /** Comes back to the application, which had been asked for `from`. */
  async function comeBack(answer: Answer, from = FROM, query = "code=c&state=s") {
    const { network, config, client } = realClient(answer);
    const { authority, clientId, redirectUri } = config;
    const request = { id: "s", data: from, request_type: "si:r", code_verifier: "v" };
    const sender = { authority, client_id: clientId, redirect_uri: redirectUri, scope: "openid" };
    window.sessionStorage.setItem("oidc.s", JSON.stringify({ ...request, ...sender }));
    const replaceUrl = vi.fn();
    configure({ reactStrictMode: true });
    renderApp(client, `/auth/callback?${query}`, replaceUrl);
    return { network, paths: () => new Set(replaceUrl.mock.calls.flat()) };
  }

  it.each<[string, Answer, string?, string?]>([
    ["a cut network", cut],
    ["a silence of 10 seconds", silent],
    ["an empty 502", status(502)],
    ["the page of a proxy", status(502, "<html>")],
    ["an error of the service", oauth("unknown_error", 500)],
    ["a cut network, without going to another site", cut, "//evil.example", "/"],
  ])("offers to try again after %s", async (_, answer, from, path = FROM) => {
    const { network, paths } = await comeBack(answer, from);
    // Once, although StrictMode runs the effect twice. The time limit starts there.
    await waitFor(() => expect(network).toHaveBeenCalledOnce());
    await timeLimit();
    await title(UNREACHABLE);
    expect(network).toHaveBeenCalledOnce();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(paths()).toEqual(new Set([path]));
  });

  it.each<[string, Answer, string, string]>([
    ["a refused code", oauth("invalid_grant", 400), "code=c&state=s", FROM],
    ["an error in the address", cut, "error=temporarily_unavailable&state=s", FROM],
    ["a return already used", cut, "code=c&state=replayed", "/"],
  ])("does not blame the network for %s", async (_, answer, query, path) => {
    const { paths } = await comeBack(answer, FROM, query);
    expect(await alert()).toBe(REFUSED);
    await title("Kimoko");
    expect(paths()).toEqual(new Set([path]));
    // Still told after a cut.
    setNetwork(false);
    await title(OFFLINE);
    expect(screen.queryByText(REFUSED)).toBeNull();
    setNetwork(true);
    expect(await alert()).toBe(REFUSED);
  });

  it("says that there is no network when it is the reason", async () => {
    setNetwork(false);
    const { paths } = await comeBack(cut);
    await title(OFFLINE);
    expect(paths()).toEqual(new Set([FROM]));
  });
});

const MFA = "Se reconnecter avec un second facteur";
const NO_LOGOUT = "Vous êtes hors connexion : reconnectez-vous au réseau pour vous déconnecter.";
const NO_MFA = "Vous êtes hors connexion : la reconnexion demande le réseau.";

it.each([
  ["Se déconnecter", NO_LOGOUT, "signoutRedirect"],
  [MFA, NO_MFA, "signinRedirect"],
] as const)("« %s » keeps the screen until it can leave", async (name, reason, redirect) => {
  const api = documentsApi();
  serve((request) =>
    new URL(request.url).pathname.includes("/organizations/")
      ? json({ status: 403, code: "MFA_REQUIRED" }, 403)
      : api(request),
  );
  const client = fakeClient(signedIn());
  vi.mocked(client.reachable).mockResolvedValue(false);
  renderApp(client);
  const leave = await screen.findByRole("button", { name });
  const click = () => act(async () => void fireEvent.click(leave));

  setNetwork(false);
  expect(leave.getAttribute("aria-disabled")).toBe("true");
  const described = leave.getAttribute("aria-describedby") ?? "";
  expect(document.getElementById(described)?.textContent).toBe(reason);
  await expectAccessible();
  await click();
  setNetwork(true);
  expect(leave.getAttribute("aria-disabled")).toBe("false");
  // Lost without a word of the browser: read again on the click.
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  await click();
  expect(client.reachable).not.toHaveBeenCalled();

  setNetwork(true);
  await click();
  expect(screen.getByText(STILL_UNREACHABLE)).toBeTruthy();
  expect(client[redirect]).not.toHaveBeenCalled();
  expect(leave.isConnected).toBe(true);
  await expectAccessible();
  vi.mocked(client.reachable).mockResolvedValue(true);
  await click();
  expect(client[redirect]).toHaveBeenCalledOnce();
});
