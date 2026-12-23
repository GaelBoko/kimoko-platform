// E10.5c: the pure rules of the check rules screen (order, state, edition, percentages, body,
// messages).
import { describe, expect, it } from "vitest";

import { ApiError } from "../../src/api/client";
import {
  PolicyError,
  policiesReadErrorKey,
  policyErrorKey,
} from "../../src/features/policies/errors";
import {
  bodyOf,
  canToggle,
  draftOf,
  formatPercent,
  groupRules,
  invalidParameter,
  isChanged,
  isEditable,
  isLowThreshold,
  parsePercent,
  recalibrate,
  RULE_ORDER,
  ruleNameKey,
  stateOf,
} from "../../src/features/policies/policies";
import { type Policy, seed } from "./fixtures";

const find = (rules: Policy[], code: string) => rules.find((p) => p.code === code) as Policy;

describe("groupRules", () => {
  it("orders the 14 rules in 9 families, whatever the server's order", () => {
    const groups = groupRules(seed().reverse());
    expect(groups.map((g) => g.family)).toEqual([
      "integrity",
      "scope",
      "security",
      "privacy",
      "hidden_metadata",
      "quality",
      "identification",
      "consent",
      "sources",
    ]);
    expect(groups.flatMap((g) => g.policies.map((p) => p.code))).toEqual(RULE_ORDER);
  });

  it("puts an unknown family last and an unknown code after the known ones", () => {
    const [first] = seed();
    const odd = { ...(first as Policy), code: "zz.new", family: "integrity" };
    const other = { ...(first as Policy), code: "aa.other", family: "elsewhere" };
    const groups = groupRules([other, odd, ...seed()]);
    expect(groups.at(-1)?.family).toBe("unknown");
    expect(groups.at(-1)?.policies.map((p) => p.code)).toEqual(["aa.other"]);
    expect(groups[0]?.policies.map((p) => p.code)).toEqual([
      "integrity.archived",
      "integrity.hash",
      "zz.new",
    ]);
    expect(ruleNameKey("zz.new")).toBe("policies.ruleUnknown");
    expect(ruleNameKey("consent.living_person_sheet")).toBe(
      "publication.rules.consentLivingPersonSheet.name",
    );
  });
});

describe("stateOf", () => {
  const base = find(seed(), "quality.legibility");
  it("says the four cases", () => {
    expect(stateOf(base)).toBe("active");
    expect(stateOf({ ...base, is_active: false, source: "organization" })).toBe("disabled");
    expect(stateOf({ ...base, is_active: false, source: "global" })).toBe("planned");
    expect(
      stateOf({ ...base, is_active: false, source: "organization", severity: "blocking" }),
    ).toBe("planned");
  });
});

describe("canToggle and isEditable", () => {
  it("offers 4 rules out of 14", () => {
    const rules = seed();
    expect(rules.filter(isEditable).map((p) => p.code)).toEqual([
      "privacy.pii",
      "privacy.signatures",
      "quality.legibility",
      "sources.unsourced",
    ]);
    expect(canToggle(find(rules, "privacy.pii"))).toBe(false);
  });

  it("keeps a rule switched off by the organization switchable back on", () => {
    const off = {
      ...find(seed(), "privacy.signatures"),
      is_active: false,
      source: "organization",
      can_disable: false,
    };
    expect(canToggle(off)).toBe(true);
    expect(isEditable(off)).toBe(true);
    expect(isEditable({ ...off, code: "zz.new" })).toBe(false);
  });
});

describe("parsePercent", () => {
  it.each([
    ["95", 0.95],
    ["95,5", 0.955],
    ["95.5", 0.955],
    ["0", 0],
    ["100", 1],
    ["60 %", 0.6],
    [" 6 0 ", 0.6],
    ["60\u00a0%", 0.6],
  ])("accepts %j", (text, value) => {
    expect(parsePercent(text)).toEqual({ kind: "value", value });
  });

  it.each(["-1", "101", "95,55", "abc", "1e2", "100,1"])("refuses %j", (text) => {
    expect(parsePercent(text)).toEqual({ kind: "invalid" });
  });

  it("takes an empty entry for the default value", () => {
    expect(parsePercent("  ")).toEqual({ kind: "empty" });
  });
});

describe("formatPercent", () => {
  it("writes a 0–1 number as a percentage in the language", () => {
    expect(formatPercent(0.955, "fr")).toBe("95,5");
    expect(formatPercent(0.955, "en")).toBe("95.5");
    expect(formatPercent(0.95, "fr")).toBe("95");
    expect(formatPercent(1, "fr")).toBe("100");
  });

  it("says nothing of a value that is not a number from 0 to 1", () => {
    expect(formatPercent("0.9", "fr")).toBeNull();
    expect(formatPercent(undefined, "fr")).toBeNull();
    expect(formatPercent(2, "fr")).toBeNull();
  });
});

describe("bodyOf", () => {
  const pii = { ...find(seed(), "privacy.pii"), parameters: { high_confidence: 0.9555 } };
  const initial = draftOf(pii, "fr");

  it("keeps an untouched value as the server sent it", () => {
    expect(initial.texts).toEqual({ high_confidence: "95,6" });
    expect(isChanged(pii, initial, initial)).toBe(false);
    expect(bodyOf(pii, initial, initial)).toEqual({
      parameters: { high_confidence: 0.9555 },
      is_active: true,
    });
  });

  it("converts a new value and leaves out an emptied one", () => {
    const typed = { ...initial, texts: { high_confidence: "90" } };
    expect(isChanged(pii, initial, typed)).toBe(true);
    expect(bodyOf(pii, initial, typed)).toEqual({
      parameters: { high_confidence: 0.9 },
      is_active: true,
    });
    const emptied = { ...initial, texts: { high_confidence: "" } };
    expect(bodyOf(pii, initial, emptied)).toEqual({ parameters: {}, is_active: true });
    const wrong = { ...initial, texts: { high_confidence: "101" } };
    expect(invalidParameter(pii, initial, wrong)).toBe("high_confidence");
  });

  it("always sends is_active, and no key the rule does not read", () => {
    const signatures = { ...find(seed(), "privacy.signatures"), parameters: { other: 1 } };
    const start = draftOf(signatures, "fr");
    const off = { ...start, active: false };
    expect(isChanged(signatures, start, off)).toBe(true);
    expect(bodyOf(signatures, start, off)).toEqual({ parameters: {}, is_active: false });
    // A blocking rule: the box is not offered, the state received is sent back.
    const blocked = { ...initial, active: false };
    expect(bodyOf(pii, initial, blocked).is_active).toBe(true);
    expect(isChanged(pii, initial, blocked)).toBe(false);
  });
});

describe("policyErrorKey", () => {
  const field = (code: string, name = "parameters.high_confidence") =>
    new PolicyError(422, "VALIDATION_ERROR", name, code);
  it.each([
    [new TypeError("network"), "policies.errors.save", "form", true, false],
    [new ApiError(503), "policies.errors.save", "form", true, false],
    [new ApiError(403, "FORBIDDEN_ACTION"), "policies.errors.forbidden", "form", false, false],
    [new ApiError(404, "NOT_FOUND"), "policies.errors.notFound", "screen", false, true],
    [
      new ApiError(409, "POLICY_NOT_WEAKENABLE"),
      "policies.errors.notWeakenable",
      "form",
      false,
      true,
    ],
    [field("OUT_OF_RANGE"), "policies.errors.range", "field", false, false],
    [field("UNKNOWN_PARAMETER"), "policies.errors.unknownParameter", "form", false, false],
    [
      field("OUT_OF_RANGE", "parameters.min_quality_score"),
      "policies.errors.unknownParameter",
      "form",
      false,
      false,
    ],
    [new ApiError(412, "VERSION_CONFLICT"), "policies.errors.conflict", "form", false, true],
    [
      new ApiError(409, "IDEMPOTENCY_KEY_REUSED"),
      "policies.errors.unexpected",
      "form",
      false,
      false,
    ],
    [new ApiError(400, null), "policies.errors.unexpected", "form", false, false],
  ])("%s", (error, key, where, retry, reread) => {
    expect(policyErrorKey(error, "privacy.pii")).toMatchObject({ key, where, retry, reread });
  });

  it("names the field of an out-of-range value, and leaves MFA to the banner", () => {
    expect(policyErrorKey(field("OUT_OF_RANGE"), "privacy.pii").field).toBe("high_confidence");
    expect(policyErrorKey(new ApiError(403, "MFA_REQUIRED")).key).toBeNull();
  });

  it("words a failed read", () => {
    expect(policiesReadErrorKey(new TypeError("x"))).toBe("policies.errors.load");
    expect(policiesReadErrorKey(new ApiError(403, "MFA_REQUIRED"))).toBeNull();
    expect(policiesReadErrorKey(new ApiError(403, "FORBIDDEN_ACTION"))).toBe(
      "policies.errors.forbidden",
    );
    expect(policiesReadErrorKey(new ApiError(404))).toBe("policies.errors.loadNotFound");
  });
});

describe("isLowThreshold", () => {
  it.each(["0,6", "0", "0.9"])("warns for %j", (text) => {
    expect(isLowThreshold(text)).toBe(true);
  });
  it.each(["1", "60", "", "abc", "101"])("does not warn for %j", (text) => {
    expect(isLowThreshold(text)).toBe(false);
  });
});

describe("recalibrate", () => {
  const before = { ...find(seed(), "quality.legibility"), parameters: { min_quality_score: 0.6 } };
  const fresh = { ...before, parameters: { min_quality_score: 0.8 }, version: 2 };
  const initial = draftOf(before, "fr");

  it("sets an untouched threshold to the value read, keeps a touched one", () => {
    expect(recalibrate(before, initial, initial, fresh, "fr").draft.texts).toEqual({
      min_quality_score: "80",
    });
    const typed = { ...initial, texts: { min_quality_score: "70" } };
    const next = recalibrate(before, initial, typed, fresh, "fr");
    expect(next.draft.texts).toEqual({ min_quality_score: "70" });
    expect(next.initial.texts).toEqual({ min_quality_score: "80" });
    expect(bodyOf(fresh, next.initial, next.draft).parameters).toEqual({ min_quality_score: 0.7 });
  });

  it("keeps a change of the box, else takes the state read", () => {
    const off = { ...fresh, is_active: false, source: "organization" };
    expect(recalibrate(before, initial, initial, off, "fr").draft.active).toBe(false);
    const unticked = { ...initial, active: false };
    expect(recalibrate(before, initial, unticked, fresh, "fr").draft.active).toBe(false);
  });
});
