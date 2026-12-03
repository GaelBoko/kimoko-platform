// Choice of the active organization (API_SPECIFICATION.md §3: `X-Organization-Id`; H-29,
// ADR 0017: the API proposes `default_organization_id`). The last choice is remembered in the
// browser as a convenience only: the API checks the membership at every request.
import type { components } from "@kimoko/api-private";

export type Me = components["schemas"]["MeOut"];
export type Membership = components["schemas"]["MembershipOut"];

const STORAGE_PREFIX = "kimoko.activeOrganization.";

/** Remembered choice if still a membership, else the organization proposed by the API. */
export function chooseActiveOrganization(me: Me, remembered: string | null): string | null {
  const ids = me.memberships.map((membership) => membership.organization.id);
  if (remembered !== null && ids.includes(remembered)) return remembered;
  if (me.default_organization_id && ids.includes(me.default_organization_id)) {
    return me.default_organization_id;
  }
  return ids[0] ?? null;
}

export function findMembership(me: Me, organizationId: string | null): Membership | undefined {
  return me.memberships.find((membership) => membership.organization.id === organizationId);
}

// Storage may be missing or refused (private window, blocked site data): never fatal.
export function readRememberedOrganization(userId: string): string | null {
  try {
    return window.localStorage.getItem(STORAGE_PREFIX + userId);
  } catch {
    return null;
  }
}

export function rememberOrganization(userId: string, organizationId: string): void {
  try {
    window.localStorage.setItem(STORAGE_PREFIX + userId, organizationId);
  } catch {
    // Not remembered: the API proposal applies at the next sign-in.
  }
}
