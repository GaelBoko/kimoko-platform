// Shared by the screen tests: a signed-in application against a faked API, and the axe check.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, configure, render } from "@testing-library/react";
import axe from "axe-core";
import { User } from "oidc-client-ts";
import type { ReactNode } from "react";
import { afterEach, beforeAll, beforeEach, expect, vi } from "vitest";

import { shouldRetry } from "../src/api/client";
import { App } from "../src/App";
import { type AuthClient, AuthProvider } from "../src/auth/AuthProvider";
import "../src/i18n";

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  const type = status < 400 ? "application/json" : "application/problem+json";
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": type, ...headers },
  });
}

export function signedIn(): User {
  return new User({
    access_token: "access-token",
    token_type: "Bearer",
    profile: { sub: "sub", iss: "https://auth.test", aud: "kimoko-web", exp: 0, iat: 0 },
    expires_at: Math.floor(Date.now() / 1000) + 300,
  });
}

export function fakeClient(
  user: User | null,
): AuthClient & { signinRedirect: ReturnType<typeof vi.fn> } {
  return {
    getUser: vi.fn().mockResolvedValue(user),
    signinRedirect: vi.fn().mockResolvedValue(undefined),
    signinRedirectCallback: vi.fn().mockResolvedValue(signedIn()),
    signinSilent: vi.fn().mockResolvedValue(null),
    signoutRedirect: vi.fn().mockResolvedValue(undefined),
    removeUser: vi.fn().mockResolvedValue(undefined),
    reachable: vi.fn().mockResolvedValue(true),
    returnState: vi.fn().mockResolvedValue(undefined),
    events: {
      addUserLoaded: () => () => undefined,
      addUserUnloaded: () => () => undefined,
      addAccessTokenExpiring: () => () => undefined,
    },
  };
}

export type Api = (request: Request) => Response;

export function serve(api: Api) {
  const fetch = vi.fn((request: Request) => Promise.resolve(api(request)));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

export function renderApp(client: AuthClient, path = "/", replaceUrl = vi.fn()) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: shouldRetry } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <AuthProvider
      client={client}
      location={new URL(path, "https://app.test")}
      replaceUrl={replaceUrl}
    >
      <QueryClientProvider client={queries}>{children}</QueryClientProvider>
    </AuthProvider>
  );
  return render(<App />, { wrapper });
}

/** The browser loses the network, or finds it again. */
export function setNetwork(online: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(online);
  act(() => void window.dispatchEvent(new Event(online ? "online" : "offline")));
}

/** Each test starts on the home address with nothing remembered. */
export function resetBetweenTests() {
  // The routes other than "Mes documents" load on demand: transformed once here, not inside the
  // first test that opens them (a screen test would then exceed the default wait of `findBy`).
  beforeAll(async () => {
    // `findBy` and `waitFor` wait 1 s by default: too short when several suites share the machine.
    configure({ asyncUtilTimeout: 5_000 });
    await Promise.all([
      import("../src/features/documents/DocumentScreen"),
      import("../src/features/documents/PageEditor"),
      import("../src/features/documents/TimelineScreen"),
      import("../src/features/session/MembersRoute"),
    ]);
  }, 60_000);
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState(null, "", "/");
    // The router restores the scroll position; jsdom does not implement it.
    window.scrollTo = () => undefined;
    // axe probes a canvas, which jsdom does not draw.
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });
}

/** No axe violation on the screen. Contrast is not computable in jsdom (checked by e2e). */
export async function expectAccessible() {
  const { violations } = await axe.run(document.body, {
    rules: { "color-contrast": { enabled: false }, region: { enabled: false } },
  });
  expect(violations.map((violation) => `${violation.id}: ${violation.help}`)).toEqual([]);
}

/** The requests of `method` sent from now on never get an answer: the button stays busy. */
export function hold(fetch: ReturnType<typeof serve>, method: string) {
  const answer = fetch.getMockImplementation();
  fetch.mockImplementation((request: Request) =>
    request.method === method
      ? new Promise<Response>(() => undefined)
      : (answer?.(request) as Promise<Response>),
  );
}
