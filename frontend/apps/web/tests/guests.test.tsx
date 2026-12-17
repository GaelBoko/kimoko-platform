import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC, document as DOCUMENT, documentsApi, openDocuments, ME } from "./documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "./support";

resetBetweenTests();

const GUEST = {
  user_id: "0193a000-0000-7000-8000-0000000000aa",
  display_name: "Awa Fictive",
  invited_by: ME,
  invited_at: "2026-12-02T08:00:00Z",
};
const MEMBERS = `/api/v1/documents/${DOC}/members`;

async function openWorkshop(
  guests: unknown[] = [],
  answer: (request: Request) => Response | null = () => null,
  can: Record<string, boolean> = { update: true, invite: true },
  state = "in_construction",
) {
  let list = guests;
  const fetch = serve(
    documentsApi((request) => {
      const path = new URL(request.url).pathname;
      if (path === `/api/v1/documents/${DOC}`) return json({ ...DOCUMENT, state, can });
      if (path === `/api/v1/documents/${DOC}/pages`) {
        return json({ items: [], next_cursor: null });
      }
      const custom = answer(request);
      if (custom !== null) {
        if (custom.ok) list = request.method === "DELETE" ? [] : [GUEST];
        return custom;
      }
      return path === MEMBERS ? json({ items: list }) : null;
    }),
  );
  renderApp(fakeClient(signedIn()));
  await openDocuments();
  fireEvent.click(await screen.findByRole("link", { name: "Mouyondzi" }));
  await screen.findByRole("heading", { name: "Mouyondzi" });
  return fetch;
}

const address = (value: string) =>
  fireEvent.change(screen.getByLabelText("Adresse d'un membre de l'organisation"), {
    target: { value },
  });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const writes = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.map(([r]) => r).filter((r) => r.method !== "GET");

describe("invited contributors (E4.7g)", () => {
  it("invites a member by address", async () => {
    const fetch = await openWorkshop([], (request) =>
      request.method === "POST" ? json(GUEST, 201) : null,
    );
    expect(await screen.findByText("Personne n'est invité sur ce document.")).toBeTruthy();
    press("Inviter");
    expect(screen.getByRole("alert").textContent).toBe("Écrivez une adresse électronique.");
    expect(writes(fetch)).toHaveLength(0);
    await expectAccessible();

    address(" awa@exemple.org ");
    press("Inviter");
    expect(await screen.findByText("Awa Fictive")).toBeTruthy();
    expect(screen.getByText("Invitation enregistrée.")).toBeTruthy();
    const sent = writes(fetch)[0];
    expect(sent?.headers.get("Idempotency-Key")).toBeTruthy();
    expect(await sent?.json()).toEqual({ email: "awa@exemple.org" });
  });

  it.each([
    ["UNKNOWN_MEMBER", "Aucun membre de l'organisation n'a cette adresse."],
    ["CANNOT_INVITE", "Vous ne pouvez pas vous inviter"],
    ["ALREADY_INVITED", "Cette personne est déjà invitée."],
  ])("explains %s under the address", async (code, message) => {
    await openWorkshop([], (request) => {
      if (request.method !== "POST") return null;
      const errors = [{ field: "email", code, message: "" }];
      return json({ status: 422, code: "VALIDATION_ERROR", errors }, 422);
    });
    await screen.findByText("Personne n'est invité sur ce document.");
    address("x@exemple.org");
    press("Inviter");
    expect((await screen.findByRole("alert")).textContent).toContain(message);
    expect(
      screen.getByLabelText("Adresse d'un membre de l'organisation").getAttribute("aria-invalid"),
    ).toBe("true");
  });

  it("removes a guest after confirmation only", async () => {
    const fetch = await openWorkshop([GUEST], (request) =>
      request.method === "DELETE" ? new Response(null, { status: 204 }) : null,
    );
    await screen.findByText("Awa Fictive");
    const opener = screen.getByRole("button", { name: "Retirer Awa Fictive" });
    opener.focus();
    fireEvent.click(opener);
    expect(screen.getByRole("alertdialog", { name: "Retirer Awa Fictive ?" })).toBeTruthy();
    await expectAccessible();
    press("Annuler");
    await waitFor(() => expect(document.activeElement).toBe(opener));
    expect(writes(fetch)).toHaveLength(0);

    fireEvent.click(opener);
    press("Retirer l'invitation");
    await waitFor(() => expect(screen.queryByText("Awa Fictive")).toBeNull());
    expect(new URL(writes(fetch)[0]?.url ?? "").pathname).toBe(`${MEMBERS}/${GUEST.user_id}`);
    expect(document.activeElement?.textContent).toBe("Contributeurs invités");
  });

  it("takes no invitation on a sealed document, but still removes", async () => {
    await openWorkshop([GUEST], () => null, { invite: true }, "sealed");
    expect(await screen.findByText("Awa Fictive")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Inviter" })).toBeNull();
    expect(screen.getByRole("button", { name: "Retirer Awa Fictive" })).toBeTruthy();
  });

  it("shows nothing and asks nothing when I may not invite", async () => {
    const fetch = await openWorkshop([GUEST], () => null, { update: false, invite: false });
    expect(screen.queryByRole("heading", { name: "Contributeurs invités" })).toBeNull();
    const asked = fetch.mock.calls.filter(([r]) => new URL(r.url).pathname === MEMBERS);
    expect(asked).toHaveLength(0);
  });
});
