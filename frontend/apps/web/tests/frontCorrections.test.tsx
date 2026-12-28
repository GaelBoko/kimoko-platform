// F1: corrections of the front audit (titles, focus, unknown addresses, retry, return path).
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  type Api,
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "./support";

resetBetweenTests();

const ORG = "0193a000-0000-7000-8000-00000000000b";
const me = {
  id: "0193a000-0000-7000-8000-0000000000ff",
  display_name: "Auteur Dev",
  email: "author@dev.local",
  orcid: null,
  locale: "fr",
  platform_roles: [],
  pending_invitations: [],
  default_organization_id: ORG,
  memberships: [
    {
      organization: { id: ORG, slug: "musee", name: "Musée du fleuve", is_main: false },
      roles: ["author"],
    },
  ],
};

const summary = {
  id: "0193a000-0000-7000-8000-0000000000d1",
  slug: "registre-du-port",
  title: "Registre du port",
  description: null,
  author_id: me.id,
  is_institutional: false,
  state: "in_construction",
  internal_visibility: "org",
  language: "fr",
  category: null,
  doc_type: null,
  continues_document_id: null,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-07T10:00:00Z",
};

/** The profile and the organization; `documents` answers everything under the documents. */
function api(
  documents: (url: URL) => Response = () => json({ items: [], next_cursor: null }),
): Api {
  return (request) => {
    const url = new URL(request.url);
    if (url.pathname === "/api/v1/me") return json(me);
    if (url.pathname.includes("/organizations/")) return json({ id: ORG, can: {} });
    return documents(url);
  };
}

function open(path: string) {
  window.history.replaceState(null, "", path);
  return renderApp(fakeClient(signedIn()));
}

const title = () => screen.findByRole("heading", { level: 1 });

describe("screens (F1)", () => {
  it("names the tab after the screen and moves the focus to the new one", async () => {
    serve(api());
    open("/");
    await title();
    await waitFor(() => expect(document.title).toBe("Bonjour Auteur Dev · Kimoko"));
    fireEvent.click(screen.getByRole("link", { name: "Mes documents" }));
    await screen.findByRole("heading", { level: 1, name: "Mes documents" });
    await waitFor(() => expect(document.title).toBe("Mes documents · Kimoko"));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
    await expectAccessible();
  });

  it("says in French that an address does not exist", async () => {
    serve(api());
    open("/nulle-part");
    expect((await title()).textContent).toBe("Adresse introuvable");
    expect(document.body.textContent).not.toContain("Not Found");
  });

  it.each(["/pages/pas-un-identifiant", "/documents/pas-un-identifiant"])(
    "does not find %s, and offers no retry",
    async (path) => {
      serve(api(() => json({ status: 422, code: "VALIDATION_ERROR" }, 422)));
      open(path);
      expect(await screen.findByText("Introuvable, ou vous n'y avez pas accès.")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
      await expectAccessible();
    },
  );

  it("offers to try again when the server fails", async () => {
    let down = true;
    serve(
      api(() =>
        down
          ? json({ status: 500, code: "INTERNAL" }, 500)
          : json({ items: [], next_cursor: null }),
      ),
    );
    open("/documents");
    // The query retries once by itself before giving up.
    const retry = await screen.findByRole("button", { name: "Réessayer" }, { timeout: 4000 });
    down = false;
    fireEvent.click(retry);
    expect(
      await screen.findByText(
        "Vous n'avez pas encore de document. Choisissez « Nouveau document ».",
      ),
    ).toBeTruthy();
  });

  it("reads the list again when it was the refresh that failed", async () => {
    let down = false;
    let title = "Registre du port";
    serve(
      api(() =>
        down
          ? json({ status: 500, code: "INTERNAL" }, 500)
          : json({ items: [{ ...summary, title }], next_cursor: null }),
      ),
    );
    open("/documents");
    await screen.findByText("Registre du port");
    const sort = screen.getByRole("combobox", { name: "Trier par" });
    fireEvent.change(sort, { target: { value: "title" } });
    await screen.findByText("Registre du port");
    // Back to the first sort: the list is still there, only its refresh fails.
    down = true;
    fireEvent.change(sort, { target: { value: "updated" } });
    const retry = await screen.findByRole("button", { name: "Réessayer" }, { timeout: 4000 });
    down = false;
    title = "Registre du port, relu";
    fireEvent.click(retry);
    expect(await screen.findByText("Registre du port, relu")).toBeTruthy();
  });

  it("tells an empty list apart from filters that match nothing", async () => {
    serve(api());
    open("/documents");
    expect(
      await screen.findByText(
        "Vous n'avez pas encore de document. Choisissez « Nouveau document ».",
      ),
    ).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "fleuve" } });
    fireEvent.submit(screen.getByRole("search"));
    expect(await screen.findByText(/^Aucun document ne correspond/)).toBeTruthy();
  });
});

describe("return after signing in again (F1)", () => {
  it("remembers the screen left by a reload", async () => {
    window.history.replaceState(null, "", "/documents");
    const client = fakeClient(null);
    renderApp(client);
    fireEvent.click(await screen.findByRole("button", { name: "Se connecter" }));
    await waitFor(() =>
      expect(client.signinRedirect).toHaveBeenCalledWith({ state: "/documents" }),
    );
  });

  it.each([
    ["/documents", "/documents"],
    ["//evil.example", "/"],
    ["/\\evil.example", "/"],
    ["https://evil.example", "/"],
    [undefined, "/"],
  ])("goes back from the state %s to %s", async (state, expected) => {
    serve(api());
    const client = fakeClient(null);
    const user = signedIn();
    vi.mocked(client.signinRedirectCallback).mockResolvedValue(Object.assign(user, { state }));
    const replaceUrl = vi.fn();
    renderApp(client, "/auth/callback", replaceUrl);
    await title();
    expect(replaceUrl).toHaveBeenCalledWith(expected);
  });
});
