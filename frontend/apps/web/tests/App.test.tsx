import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { User } from "oidc-client-ts";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { shouldRetry } from "../src/api/client";
import { App } from "../src/App";
import { type AuthClient, AuthProvider } from "../src/auth/AuthProvider";
import "../src/i18n";

const MAIN = "0193a000-0000-7000-8000-00000000000a";
const OTHER = "0193a000-0000-7000-8000-00000000000b";

const me = {
  id: "0193a000-0000-7000-8000-0000000000ff",
  display_name: "Auteur Dev",
  email: "author@dev.local",
  orcid: null,
  locale: "fr",
  platform_roles: [],
  default_organization_id: OTHER,
  memberships: [
    {
      organization: { id: MAIN, slug: "plateforme", name: "Plateforme", is_main: true },
      roles: ["visitor"],
    },
    {
      organization: { id: OTHER, slug: "musee", name: "Musée du fleuve", is_main: false },
      roles: ["author", "org_admin"],
    },
  ],
};

function organization(id: string) {
  const summary = me.memberships.find((m) => m.organization.id === id)?.organization;
  return { ...summary, hosting_country: "CG", public_profile: {}, settings: null, can: {} };
}

function json(body: unknown, status = 200): Response {
  const type = status < 400 ? "application/json" : "application/problem+json";
  return new Response(JSON.stringify(body), { status, headers: { "content-type": type } });
}

function signedIn(): User {
  return new User({
    access_token: "access-token",
    token_type: "Bearer",
    profile: { sub: "sub", iss: "https://auth.test", aud: "kimoko-web", exp: 0, iat: 0 },
    expires_at: Math.floor(Date.now() / 1000) + 300,
  });
}

function fakeClient(user: User | null): AuthClient & { signinRedirect: ReturnType<typeof vi.fn> } {
  return {
    getUser: vi.fn().mockResolvedValue(user),
    signinRedirect: vi.fn().mockResolvedValue(undefined),
    signinRedirectCallback: vi.fn().mockResolvedValue(signedIn()),
    signoutRedirect: vi.fn().mockResolvedValue(undefined),
    removeUser: vi.fn().mockResolvedValue(undefined),
    events: {
      addUserLoaded: () => () => undefined,
      addUserUnloaded: () => () => undefined,
      addSilentRenewError: () => () => undefined,
    },
  };
}

type Api = (request: Request) => Response;

function serve(api: Api) {
  const fetch = vi.fn((request: Request) => Promise.resolve(api(request)));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

/** Default API: the profile above and each organization of its memberships. */
const defaultApi: Api = (request) => {
  const path = new URL(request.url).pathname;
  if (path === "/api/v1/me") return json(me);
  const id = path.split("/").pop() ?? "";
  return json(organization(id));
};

function renderApp(client: AuthClient, path = "/", replaceUrl = vi.fn()) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: shouldRetry } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <AuthProvider
      client={client}
      location={{ pathname: path, href: `https://app.test${path}` }}
      replaceUrl={replaceUrl}
    >
      <QueryClientProvider client={queries}>{children}</QueryClientProvider>
    </AuthProvider>
  );
  return render(<App />, { wrapper });
}

function activeOrganization(): HTMLSelectElement {
  return screen.getByRole<HTMLSelectElement>("combobox", { name: "Organisation active" });
}

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("sign-in", () => {
  it("offers to sign in when no session is open", async () => {
    const client = fakeClient(null);
    renderApp(client);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Kimoko");
    fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
    expect(client.signinRedirect).toHaveBeenCalledWith({});
  });

  it("exchanges the code once on the callback address, then leaves it", async () => {
    serve(defaultApi);
    const client = fakeClient(null);
    const replaceUrl = vi.fn();
    renderApp(client, "/auth/callback", replaceUrl);
    expect(await screen.findByRole("heading", { name: "Bonjour Auteur Dev" })).toBeTruthy();
    expect(client.signinRedirectCallback).toHaveBeenCalledOnce();
    expect(replaceUrl).toHaveBeenCalledWith("/");
  });

  it("says so when the callback fails, without details", async () => {
    const client = fakeClient(null);
    vi.mocked(client.signinRedirectCallback).mockRejectedValue(new Error("invalid_grant: secret"));
    renderApp(client, "/auth/callback");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "La connexion n'a pas abouti. Vous pouvez réessayer.",
    );
    expect(document.body.textContent).not.toContain("invalid_grant");
  });

  it("returns to the sign-in screen when the API refuses the token", async () => {
    serve((request) =>
      new URL(request.url).pathname === "/api/v1/me"
        ? json({ status: 401, code: "UNAUTHENTICATED" }, 401)
        : defaultApi(request),
    );
    const client = fakeClient(signedIn());
    renderApp(client);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Votre session a expiré. Reconnectez-vous pour continuer.",
    );
    expect(client.removeUser).toHaveBeenCalled();
  });
});

describe("active organization", () => {
  it("starts on the organization proposed by the API and shows my roles there", async () => {
    const fetch = serve(defaultApi);
    renderApp(fakeClient(signedIn()));
    expect(await screen.findByRole("heading", { name: "Musée du fleuve" })).toBeTruthy();
    expect(activeOrganization().value).toBe(OTHER);
    expect(screen.getByText("Auteur")).toBeTruthy();
    expect(screen.getByText("Administrateur d'organisation")).toBeTruthy();
    expect(await screen.findByText("Pays d'hébergement : CG")).toBeTruthy();
    const call = fetch.mock.calls
      .map(([r]) => r)
      .find((r) => r.url.endsWith(`/organizations/${OTHER}`));
    expect(call?.headers.get("X-Organization-Id")).toBe(OTHER);
    expect(call?.headers.get("Authorization")).toBe("Bearer access-token");
  });

  it("switches organization and remembers the choice", async () => {
    serve(defaultApi);
    const first = renderApp(fakeClient(signedIn()));
    await waitFor(() => expect(activeOrganization().value).toBe(OTHER));
    fireEvent.change(activeOrganization(), { target: { value: MAIN } });
    expect(await screen.findByRole("heading", { name: "Plateforme" })).toBeTruthy();
    expect(screen.getByText("Organisation principale")).toBeTruthy();
    first.unmount();

    renderApp(fakeClient(signedIn()));
    expect(await screen.findByRole("heading", { name: "Plateforme" })).toBeTruthy();
  });

  it("says when I belong to no organization", async () => {
    serve(() => json({ ...me, memberships: [], default_organization_id: null }));
    renderApp(fakeClient(signedIn()));
    expect(
      await screen.findByText("Vous n'êtes membre d'aucune organisation pour le moment."),
    ).toBeTruthy();
  });
});

describe("second factor (SEC-01)", () => {
  it("proposes to sign in again with a second factor on MFA_REQUIRED", async () => {
    serve((request) =>
      new URL(request.url).pathname === "/api/v1/me"
        ? json(me)
        : json({ status: 403, code: "MFA_REQUIRED" }, 403),
    );
    const client = fakeClient(signedIn());
    renderApp(client);
    const button = await screen.findByRole("button", {
      name: "Se reconnecter avec un second facteur",
    });
    await act(async () => {
      fireEvent.click(button);
    });
    expect(client.signinRedirect).toHaveBeenCalledWith({ acr_values: "mfa" });
  });
});
