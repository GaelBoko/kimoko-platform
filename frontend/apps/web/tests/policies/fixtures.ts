// Fictitious check rules of an organization (E10.5c), as migration E10.1 seeds them.
import type { components } from "@kimoko/api-private";

type Policy = components["schemas"]["PublicationPolicyOut"];

const rule = (
  code: string,
  family: string,
  severity: string,
  patch: Partial<Policy> = {},
): Policy => ({
  code,
  name: "NOM-SERVEUR-CANARI",
  family,
  severity,
  rejects_definitively: false,
  is_active: true,
  parameters: {},
  source: "global",
  version: 1,
  global_version: 1,
  can_disable: severity !== "blocking",
  ...patch,
});

/** The 14 rules, sorted by code as the server sends them. */
export function seed(patches: Record<string, Partial<Policy>> = {}): Policy[] {
  const rules = [
    rule("integrity.archived", "integrity", "blocking"),
    rule("integrity.hash", "integrity", "blocking"),
    rule("scope.exact", "scope", "blocking"),
    rule("security.antivirus", "security", "blocking", { rejects_definitively: true }),
    rule("security.formats", "security", "blocking"),
    rule("privacy.pii", "privacy", "blocking"),
    rule("privacy.signatures", "privacy", "warning"),
    rule("hidden_metadata.strip", "hidden_metadata", "blocking"),
    rule("quality.legibility", "quality", "warning"),
    rule("identification.org_rights", "identification", "blocking"),
    rule("consent.required", "consent", "blocking"),
    rule("consent.sacred", "consent", "blocking", { rejects_definitively: true }),
    rule("consent.living_person_sheet", "consent", "blocking", { is_active: false }),
    rule("sources.unsourced", "sources", "info"),
  ].map((policy) => ({ ...policy, ...patches[policy.code] }));
  return rules.sort((a, b) => a.code.localeCompare(b.code));
}

export type { Policy };
