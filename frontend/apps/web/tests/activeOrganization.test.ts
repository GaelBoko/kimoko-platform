import { afterEach, describe, expect, it, vi } from "vitest";

import {
  chooseActiveOrganization,
  type Me,
  readRememberedOrganization,
  rememberOrganization,
} from "../src/features/session/activeOrganization";

const A = "0193a000-0000-7000-8000-00000000000a";
const B = "0193a000-0000-7000-8000-00000000000b";

function me(defaultId: string | null, ...ids: string[]): Me {
  return {
    id: "0193a000-0000-7000-8000-0000000000ff",
    display_name: "Auteur",
    email: "author@dev.local",
    orcid: null,
    locale: "fr",
    platform_roles: [],
    pending_invitations: [],
    default_organization_id: defaultId,
    memberships: ids.map((id) => ({
      organization: { id, slug: id.slice(-1), name: id.slice(-1), is_main: id === A },
      roles: ["visitor"],
    })),
  };
}

describe("chooseActiveOrganization", () => {
  it("follows the API proposal by default (H-29)", () => {
    expect(chooseActiveOrganization(me(B, A, B), null)).toBe(B);
  });

  it("keeps the remembered choice while it is still a membership", () => {
    expect(chooseActiveOrganization(me(B, A, B), A)).toBe(A);
  });

  it("drops a remembered organization the user left", () => {
    expect(chooseActiveOrganization(me(B, B), A)).toBe(B);
  });

  it("falls back to the first membership, or none", () => {
    expect(chooseActiveOrganization(me(null, A, B), null)).toBe(A);
    expect(chooseActiveOrganization(me(null), null)).toBeNull();
  });
});

describe("remembered organization", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("is kept per user", () => {
    rememberOrganization("u1", A);
    expect(readRememberedOrganization("u1")).toBe(A);
    expect(readRememberedOrganization("u2")).toBeNull();
  });

  it("never fails when the browser refuses storage", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    expect(() => rememberOrganization("u1", A)).not.toThrow();
    expect(readRememberedOrganization("u1")).toBeNull();
  });
});
