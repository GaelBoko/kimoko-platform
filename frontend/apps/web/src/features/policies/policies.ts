// Check rules of the organization as the screen shows them (E10.5c, pure). The server sends the
// rules sorted by code: the screen orders them by family. Nothing it sends is shown as such: the
// rule names come from RULES (never `name`), the rest through fixed words.
import type { components } from "@kimoko/api-private";

import { RULES } from "../publication/checks";

export type Policy = components["schemas"]["PublicationPolicyOut"];
export type PolicyBody = components["schemas"]["PublicationPolicyIn"];

export const FAMILY_ORDER = [
  "integrity",
  "scope",
  "security",
  "privacy",
  "hidden_metadata",
  "quality",
  "identification",
  "consent",
  "sources",
] as const;

/** The 14 rules of migration E10.1, in the order of the screen. */
export const RULE_ORDER = [
  "integrity.archived",
  "integrity.hash",
  "scope.exact",
  "security.antivirus",
  "security.formats",
  "privacy.pii",
  "privacy.signatures",
  "hidden_metadata.strip",
  "quality.legibility",
  "identification.org_rights",
  "consent.required",
  "consent.sacred",
  "consent.living_person_sheet",
  "sources.unsourced",
];

/**
 * Parameters the organization may set, per rule (hypothesis 3: the contract does not list them;
 * policy_settings.py reads these two, numbers from 0 to 1).
 */
export const EDITABLE_PARAMETERS: Record<string, string[]> = {
  "privacy.pii": ["high_confidence"],
  "quality.legibility": ["min_quality_score"],
};

export interface PolicyGroup {
  /** One of FAMILY_ORDER, or "unknown" for every other family. */
  family: string;
  policies: Policy[];
}

const rank = (list: readonly string[], value: string) => {
  const index = list.indexOf(value);
  return index === -1 ? list.length : index;
};

export function groupRules(items: Policy[]): PolicyGroup[] {
  const groups = new Map<string, Policy[]>();
  for (const policy of items) {
    const family = (FAMILY_ORDER as readonly string[]).includes(policy.family)
      ? policy.family
      : "unknown";
    groups.set(family, [...(groups.get(family) ?? []), policy]);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => rank(FAMILY_ORDER, a) - rank(FAMILY_ORDER, b))
    .map(([family, policies]) => ({
      family,
      policies: [...policies].sort(
        (a, b) =>
          rank(RULE_ORDER, a.code) - rank(RULE_ORDER, b.code) || a.code.localeCompare(b.code),
      ),
    }));
}

/** i18n key of the rule's name; an unknown code is "another rule". */
export function ruleNameKey(code: string): string {
  const rule = RULES[code];
  return rule === undefined ? "policies.ruleUnknown" : `publication.rules.${rule}.name`;
}

/** Hypothesis 2 (spec §0.2): only a non-blocking rule switched off by the organization is "off". */
export function stateOf(policy: Policy): "active" | "disabled" | "planned" {
  if (policy.is_active) return "active";
  if (policy.source === "organization" && policy.severity !== "blocking") return "disabled";
  return "planned";
}

/** `can_disable` turns false once the rule is off: switching it back on stays possible. */
export function canToggle(policy: Policy): boolean {
  return policy.can_disable || stateOf(policy) === "disabled";
}

export function isEditable(policy: Policy): boolean {
  if (RULES[policy.code] === undefined) return false;
  return EDITABLE_PARAMETERS[policy.code] !== undefined || canToggle(policy);
}

export type Percent = { kind: "empty" } | { kind: "value"; value: number } | { kind: "invalid" };

/** A percentage typed from 0 to 100, one decimal at most, as the 0–1 number the API reads. */
export function parsePercent(text: string): Percent {
  const cleaned = text.replace(/[\s%]/g, "");
  if (cleaned === "") return { kind: "empty" };
  if (!/^\d{1,3}([.,]\d)?$/.test(cleaned)) return { kind: "invalid" };
  const percent = Number(cleaned.replace(",", "."));
  if (percent > 100) return { kind: "invalid" };
  const value = Math.round(percent * 10) / 1000;
  return value >= 0 && value <= 1 ? { kind: "value", value } : { kind: "invalid" };
}

/** A valid entry below 1 % (0 included): likely typed on the 0–1 scale; said, not refused. */
export function isLowThreshold(text: string): boolean {
  const parsed = parsePercent(text);
  return parsed.kind === "value" && parsed.value < 0.01;
}

/** A 0–1 number as a percentage in `language` ("95,5"); null when not a number from 0 to 1. */
export function formatPercent(raw: unknown, language: string): string | null {
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw < 0 || raw > 1) return null;
  return new Intl.NumberFormat(language, {
    maximumFractionDigits: 1,
    useGrouping: false,
  }).format(Math.round(raw * 1000) / 10);
}

/** What the form holds: the text of each parameter, and the box "Règle active". */
export interface PolicyDraft {
  texts: Record<string, string>;
  active: boolean;
}

export function draftOf(policy: Policy, language: string): PolicyDraft {
  const keys = EDITABLE_PARAMETERS[policy.code] ?? [];
  return {
    texts: Object.fromEntries(
      keys.map((key) => [key, formatPercent(policy.parameters[key], language) ?? ""]),
    ),
    active: policy.is_active,
  };
}

const touched = (initial: PolicyDraft, draft: PolicyDraft, key: string) =>
  (draft.texts[key] ?? "") !== (initial.texts[key] ?? "");

export function isChanged(policy: Policy, initial: PolicyDraft, draft: PolicyDraft): boolean {
  const keys = EDITABLE_PARAMETERS[policy.code] ?? [];
  return (
    keys.some((key) => touched(initial, draft, key)) ||
    (canToggle(policy) && draft.active !== policy.is_active)
  );
}

/** The first parameter whose new text is not a valid percentage, or null. */
export function invalidParameter(
  policy: Policy,
  initial: PolicyDraft,
  draft: PolicyDraft,
): string | null {
  const keys = EDITABLE_PARAMETERS[policy.code] ?? [];
  return (
    keys.find(
      (key) =>
        touched(initial, draft, key) && parsePercent(draft.texts[key] ?? "").kind === "invalid",
    ) ?? null
  );
}

/**
 * Body of the PUT: `parameters` replaces the previous ones, so every known key is sent again
 * (untouched: the server's value as it is; emptied: left out, the default applies). No other key.
 */
export function bodyOf(policy: Policy, initial: PolicyDraft, draft: PolicyDraft): PolicyBody {
  const parameters: Record<string, unknown> = {};
  for (const key of EDITABLE_PARAMETERS[policy.code] ?? []) {
    if (!touched(initial, draft, key)) {
      if (key in policy.parameters) parameters[key] = policy.parameters[key];
      continue;
    }
    const parsed = parsePercent(draft.texts[key] ?? "");
    if (parsed.kind === "value") parameters[key] = parsed.value;
  }
  return { parameters, is_active: canToggle(policy) ? draft.active : policy.is_active };
}

/**
 * The form once the rule is read again (412, 409, reconnection): untouched thresholds take the
 * value read, touched ones are kept; the box keeps a change, else takes the state read.
 */
export function recalibrate(
  before: Policy,
  initial: PolicyDraft,
  draft: PolicyDraft,
  fresh: Policy,
  language: string,
): { initial: PolicyDraft; draft: PolicyDraft } {
  const next = draftOf(fresh, language);
  const texts = Object.fromEntries(
    Object.entries(next.texts).map(([key, text]) => [
      key,
      touched(initial, draft, key) ? (draft.texts[key] ?? "") : text,
    ]),
  );
  const active = draft.active !== before.is_active ? draft.active : fresh.is_active;
  return { initial: next, draft: { texts, active } };
}
