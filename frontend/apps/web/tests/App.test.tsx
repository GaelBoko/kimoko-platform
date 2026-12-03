import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
  pending_invitations: [],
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
  vi.restoreAllMocks();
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

describe("members (E1.6b)", () => {
  const ADA = "0193a000-0000-7000-8000-0000000000a1";
  const BEN = "0193a000-0000-7000-8000-0000000000b2";
  const members = [
    {
      user_id: ADA,
      display_name: "Ada",
      email: "ada@dev.local",
      roles: ["org_admin"],
      joined_at: "2026-12-01T08:00:00Z",
    },
    {
      user_id: BEN,
      display_name: "Ben",
      email: "ben@dev.local",
      roles: ["author"],
      joined_at: "2026-12-02T08:00:00Z",
    },
  ];

  /** API of an administrator of OTHER; `answer` overrides the member routes. */
  function adminApi(answer: (request: Request, path: string) => Response | null): Api {
    return (request) => {
      const path = new URL(request.url).pathname;
      if (path.includes("/members")) {
        const custom = answer(request, path);
        if (custom !== null) return custom;
      }
      if (path === `/api/v1/organizations/${OTHER}`) {
        return json({
          ...organization(OTHER),
          can: { manage_members: true, manage_settings: true },
        });
      }
      return defaultApi(request);
    };
  }

  async function openMembers() {
    fireEvent.click(await screen.findByRole("button", { name: "Gérer les membres" }));
  }

  it("lists the members with their roles, page by page", async () => {
    serve(
      adminApi((request) => {
        const cursor = new URL(request.url).searchParams.get("cursor");
        return cursor === null
          ? json({ items: [members[0]], next_cursor: "c1" })
          : json({ items: [members[1]], next_cursor: null });
      }),
    );
    renderApp(fakeClient(signedIn()));
    await openMembers();
    expect(await screen.findByRole("heading", { name: "Membres de Musée du fleuve" })).toBeTruthy();
    expect(await screen.findByText("ada@dev.local")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Afficher plus de membres" }));
    expect(await screen.findByText("ben@dev.local")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Afficher plus de membres" })).toBeNull();
    // Not the main organization: no "Visiteur" role offered.
    expect(screen.queryByRole("checkbox", { name: "Visiteur" })).toBeNull();
  });

  it("saves the roles of a member", async () => {
    const bodies: unknown[] = [];
    const fetch = serve(
      adminApi((request, path) => {
        if (request.method === "PUT") {
          return json({ ...members[1], roles: ["archivist", "author"] });
        }
        return path.endsWith("/members") ? json({ items: [members[1]], next_cursor: null }) : null;
      }),
    );
    renderApp(fakeClient(signedIn()));
    await openMembers();
    await screen.findByText("ben@dev.local");
    // The invitation form offers the same roles: look inside the member list.
    const list = within(screen.getByRole("list"));
    const archivist = list.getByRole("checkbox", { name: "Archiviste référent" });
    const save = screen.getByRole("button", { name: "Enregistrer les rôles" });
    expect(save).toHaveProperty("disabled", true);
    fireEvent.click(archivist);
    fireEvent.click(save);
    await waitFor(() => expect(fetch.mock.calls.some(([r]) => r.method === "PUT")).toBe(true));
    const put = fetch.mock.calls.map(([r]) => r).find((r) => r.method === "PUT");
    bodies.push(await put?.json());
    expect(put?.url).toContain(`/organizations/${OTHER}/members/${BEN}/roles`);
    expect(bodies[0]).toEqual({ roles: ["archivist", "author"] });
  });

  it("explains why the last administrator cannot go", async () => {
    serve(
      adminApi((request, path) => {
        if (request.method === "DELETE") return json({ status: 409, code: "LAST_ORG_ADMIN" }, 409);
        return path.endsWith("/members") ? json({ items: [members[0]], next_cursor: null }) : null;
      }),
    );
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderApp(fakeClient(signedIn()));
    await openMembers();
    fireEvent.click(await screen.findByRole("button", { name: "Retirer de l'organisation" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "L'organisation doit garder au moins un administrateur : nommez-en un autre avant.",
    );
  });

  it("says when I may not manage the members", async () => {
    serve(adminApi(() => json({ status: 403, code: "FORBIDDEN_ACTION" }, 403)));
    renderApp(fakeClient(signedIn()));
    await openMembers();
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Vous n'avez pas le droit de gérer les membres de cette organisation.",
    );
  });

  it("does nothing when the removal is not confirmed", async () => {
    const fetch = serve(
      adminApi((_, path) =>
        path.endsWith("/members") ? json({ items: [members[1]], next_cursor: null }) : null,
      ),
    );
    vi.spyOn(window, "confirm").mockReturnValue(false);
    renderApp(fakeClient(signedIn()));
    await openMembers();
    fireEvent.click(await screen.findByRole("button", { name: "Retirer de l'organisation" }));
    expect(fetch.mock.calls.some(([r]) => r.method === "DELETE")).toBe(false);
  });

  it("asks for the second factor when the list requires it", async () => {
    serve(adminApi(() => json({ status: 403, code: "MFA_REQUIRED" }, 403)));
    renderApp(fakeClient(signedIn()));
    await openMembers();
    expect(
      await screen.findByRole("button", { name: "Se reconnecter avec un second facteur" }),
    ).toBeTruthy();
    // The banner says it all: no second, generic error message.
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });
});

describe("invitations (E1.5e)", () => {
  const INVITATION = "0193a000-0000-7000-8000-0000000000c3";
  const THIRD = "0193a000-0000-7000-8000-00000000000c";
  const pending = {
    id: INVITATION,
    organization: { id: THIRD, slug: "archives", name: "Archives du Kouilou", is_main: false },
    roles: ["author"],
    expires_at: "2026-12-17T12:00:00Z",
  };

  /** Administrator of OTHER; `invitations` answers POST .../invitations. */
  function inviteApi(invitations: (request: Request) => Response): Api {
    return (request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/invitations")) return invitations(request);
      if (path.endsWith("/members")) return json({ items: [], next_cursor: null });
      if (path === `/api/v1/organizations/${OTHER}`) {
        return json({ ...organization(OTHER), can: { manage_members: true } });
      }
      return defaultApi(request);
    };
  }

  async function invite(email: string, role: string) {
    fireEvent.click(await screen.findByRole("button", { name: "Gérer les membres" }));
    fireEvent.change(await screen.findByLabelText("Adresse e-mail"), {
      target: { value: email },
    });
    const roles = screen.getByRole("group", { name: "Rôles proposés" });
    fireEvent.click(within(roles).getByRole("checkbox", { name: role }));
    fireEvent.click(screen.getByRole("button", { name: "Envoyer l'invitation" }));
  }

  it("invites an address with the chosen roles", async () => {
    const fetch = serve(
      inviteApi(() =>
        json(
          {
            id: INVITATION,
            email: "zoe@example.org",
            roles: ["author"],
            expires_at: pending.expires_at,
          },
          201,
        ),
      ),
    );
    renderApp(fakeClient(signedIn()));
    await invite("Zoe@Example.org", "Auteur");
    expect(await screen.findByText(/^Invitation enregistrée pour zoe@example\.org/)).toBeTruthy();
    const post = fetch.mock.calls.map(([r]) => r).find((r) => r.method === "POST");
    expect(post?.url).toContain(`/organizations/${OTHER}/invitations`);
    expect(await post?.json()).toEqual({ email: "Zoe@Example.org", roles: ["author"] });
  });

  it("says when the person is already a member", async () => {
    serve(inviteApi(() => json({ status: 409, code: "MEMBER_ALREADY_EXISTS" }, 409)));
    renderApp(fakeClient(signedIn()));
    await invite("ben@dev.local", "Archiviste référent");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Cette personne est déjà membre de l'organisation : modifiez ses rôles dans la liste.",
    );
  });

  it("shows my pending invitations and accepts one", async () => {
    let accepted = false;
    const joined = {
      organization: pending.organization,
      roles: ["author"],
    };
    const fetch = serve((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/me/invitations/${INVITATION}:accept`) {
        accepted = true;
        return json(joined);
      }
      if (path === "/api/v1/me") {
        return json(
          accepted
            ? { ...me, memberships: [...me.memberships, joined], pending_invitations: [] }
            : { ...me, pending_invitations: [pending] },
        );
      }
      if (path === `/api/v1/organizations/${THIRD}`) {
        return json({
          ...joined.organization,
          hosting_country: "CG",
          public_profile: {},
          settings: null,
          can: {},
        });
      }
      return defaultApi(request);
    });
    renderApp(fakeClient(signedIn()));
    expect(await screen.findByText("Archives du Kouilou vous invite")).toBeTruthy();
    expect(screen.getByText("Rôles proposés : Auteur")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Accepter l'invitation de Archives du Kouilou" }),
    );
    await waitFor(() => expect(activeOrganization().value).toBe(THIRD));
    expect(screen.queryByText("Archives du Kouilou vous invite")).toBeNull();
    const post = fetch.mock.calls.map(([r]) => r).find((r) => r.method === "POST");
    expect(post?.url).toContain(`/me/invitations/${INVITATION}:accept`);
  });

  it("says when an invitation is no longer valid", async () => {
    serve((request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith(":accept")) return json({ status: 404, code: "NOT_FOUND" }, 404);
      if (path === "/api/v1/me") return json({ ...me, pending_invitations: [pending] });
      return defaultApi(request);
    });
    renderApp(fakeClient(signedIn()));
    fireEvent.click(
      await screen.findByRole("button", { name: "Accepter l'invitation de Archives du Kouilou" }),
    );
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Cette invitation n'est plus valable : demandez-en une nouvelle.",
    );
  });
});
