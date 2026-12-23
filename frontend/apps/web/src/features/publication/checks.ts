// Results of the publication checks, as the screen shows them (E10.5b, pure). Only `passed` is a
// success (INV-11): a doubt lifted stays apart, an unknown value is never taken for a success.
// Nothing the server sends is shown as such: rule, outcome, severity, target and details go
// through the lists below (allow lists), and anything else is said in generic words.
import type { components } from "@kimoko/api-private";
import type { TFunction } from "i18next";

import type { ArchivedPage, Block, RequestRecord } from "./queries";

export type CheckResult = components["schemas"]["PublicationCheckResultOut"];
export type CheckRun = components["schemas"]["PublicationCheckRunOut"];
type Target = components["schemas"]["PublicationCheckTargetOut"];

/** Rules known to the screen, with their i18n key (a code holds dots, read by i18next as nesting). */
export const RULES: Record<string, string> = {
  "integrity.archived": "integrityArchived",
  "integrity.hash": "integrityHash",
  "scope.exact": "scopeExact",
  "security.antivirus": "securityAntivirus",
  "security.formats": "securityFormats",
  "privacy.pii": "privacyPii",
  "privacy.signatures": "privacySignatures",
  "hidden_metadata.strip": "hiddenMetadataStrip",
  "quality.legibility": "qualityLegibility",
  "identification.org_rights": "identificationOrgRights",
  "consent.required": "consentRequired",
  "consent.sacred": "consentSacred",
  "consent.living_person_sheet": "consentLivingPersonSheet",
  "sources.unsourced": "sourcesUnsourced",
};
const OUTCOMES = ["passed", "failed", "uncertain", "error", "skipped"] as const;
export type DisplayOutcome = (typeof OUTCOMES)[number] | "lifted" | "unknown";
export const SEVERITIES = ["blocking", "warning", "info"] as const;
export type Severity = (typeof SEVERITIES)[number] | "unknown";
export const ENTITY_TYPES = ["EMAIL_ADDRESS", "IBAN_CODE", "PHONE_NUMBER"] as const;
/** Reasons a message may be specific to (spec §0); any other is ignored. */
export const REASONS = [
  "NOT_ARCHIVED",
  "OUTSIDE_SCOPE",
  "NO_VALID_CONSENT",
  "NOT_PUBLISHABLE",
  "NOT_SCANNED",
  "INFECTED",
  "HASH_MISMATCH",
  "REJECTED_TYPE",
  "EMPTY_PAGE",
  "LOW_QUALITY",
  "NOT_AVAILABLE",
  "NOT_SEALED",
  "MANIFEST_MISMATCH",
  "MISMATCH",
  "MISSING",
  "UNREADABLE",
  "ERROR",
  "NOT_EXAMINED",
  "NOT_INSPECTED",
  "TYPE_NOT_ALLOWED",
  "MEDIA_TYPE_MISMATCH",
  "ACTIVE_CONTENT",
  "PHASE_2",
  "RULE_ERROR",
];
const SENSITIVITIES = ["identifiable_person", "community_knowledge"];

const SEVERITY_ORDER: Severity[] = ["blocking", "warning", "info", "unknown"];
const OUTCOME_ORDER: DisplayOutcome[] = [
  "failed",
  "uncertain",
  "error",
  "skipped",
  "unknown",
  "lifted",
  "passed",
];

export function displayOutcome(result: CheckResult): DisplayOutcome {
  if (result.outcome === "uncertain" && result.overridden) return "lifted";
  return (OUTCOMES as readonly string[]).includes(result.outcome)
    ? (result.outcome as DisplayOutcome)
    : "unknown";
}

export function severityOf(result: CheckResult): Severity {
  return (SEVERITIES as readonly string[]).includes(result.severity)
    ? (result.severity as Severity)
    : "unknown";
}

export interface SafeDetails {
  reason: string | null;
  /** Known types, then "other" once for any unknown one. */
  entityTypes: string[];
  sensitivity: string | null;
  unsourcedBlocks: number;
}

/** The only details read: never a confidence, a score, a count or an excerpt (spec §0). */
export function safeDetails(result: CheckResult): SafeDetails {
  const { reason, entity_types: types, sensitivity, unsourced_blocks: unsourced } = result.details;
  const listed = Array.isArray(types) ? types : [];
  const known = ENTITY_TYPES.filter((type) => listed.includes(type));
  const other = listed.some((type) => !(ENTITY_TYPES as readonly unknown[]).includes(type));
  return {
    reason: typeof reason === "string" && REASONS.includes(reason) ? reason : null,
    entityTypes: other ? [...known, "other"] : known,
    sensitivity:
      typeof sensitivity === "string" && SENSITIVITIES.includes(sensitivity) ? sensitivity : null,
    unsourcedBlocks:
      typeof unsourced === "number" && Number.isInteger(unsourced) && unsourced > 0 ? unsourced : 0,
  };
}

export function targetLabel(t: TFunction, target: Target): string {
  const base = "publication.checks.target";
  switch (target.type) {
    case "request":
      return t(`${base}.request`);
    case "page":
      return target.number == null
        ? t(`${base}.pageUnknown`)
        : t(`${base}.page`, { number: target.number });
    case "block":
      return target.page_number == null || target.block_position == null
        ? t(`${base}.blockUnknown`)
        : t(`${base}.block`, { page: target.page_number, position: target.block_position });
    case "file":
      return t(`${base}.file`);
  }
  return t(`${base}.unknown`);
}

export interface RowLink {
  pageId: string;
  blockId?: string;
  kind: "page" | "block" | "consents";
  label: string;
}

export interface CheckRow {
  result: CheckResult;
  outcome: DisplayOutcome;
  severity: Severity;
  ruleName: string;
  severityLabel: string;
  targetLabel: string;
  fix: string;
  link: RowLink | null;
}

/** What to do: the most specific message known (spec §4), never the server's words. */
export function fixMessage(t: TFunction, row: Pick<CheckRow, "result" | "outcome">): string {
  const { result, outcome } = row;
  if (outcome === "passed") return t("publication.checks.fix.passed");
  if (outcome === "lifted") return t("publication.checks.liftedHelp");
  const generic = `publication.checks.fix.${outcome}`;
  const rule = RULES[result.policy_code];
  if (outcome === "unknown" || rule === undefined) return t(generic);
  const details = safeDetails(result);
  const own = `publication.rules.${rule}.fix.${outcome}`;
  const specific =
    details.sensitivity === "community_knowledge"
      ? `${own}_community`
      : details.reason === null
        ? null
        : `${own}_${details.reason.toLowerCase()}`;
  const types = (details.entityTypes.length > 0 ? details.entityTypes : ["other"])
    .map((type) => t(`publication.checks.entityTypes.${type}`))
    .join(", ");
  return t(specific === null ? [own, generic] : [specific, own, generic], { types });
}

/** Where a row leads: its page, its block when its id is already known, or the consents. */
function linkOf(
  t: TFunction,
  result: CheckResult,
  pageByNumber: Map<number | null, ArchivedPage>,
  blocksOf: (pageId: string) => Block[] | undefined,
): RowLink | null {
  const { target } = result;
  const number = target.type === "page" ? target.number : target.page_number;
  if ((target.type !== "page" && target.type !== "block") || number == null) return null;
  const page = pageByNumber.get(number);
  if (page === undefined) return null;
  const position = target.type === "block" ? target.block_position : null;
  const block =
    position == null ? undefined : blocksOf(page.id)?.find((item) => item.position === position);
  const blockId = block === undefined ? {} : { blockId: block.id };
  if (result.policy_code === "consent.required") {
    return {
      pageId: page.id,
      ...blockId,
      kind: "consents",
      label: t("publication.checks.manageConsents", { page: number }),
    };
  }
  if (position == null) {
    return {
      pageId: page.id,
      kind: "page",
      label: t("publication.checks.goToPage", { page: number }),
    };
  }
  return {
    pageId: page.id,
    ...blockId,
    kind: "block",
    label: t("publication.checks.goToBlock", { page: number, position }),
  };
}

export interface CheckRows {
  /** One row per result not passed, or of a rule not all passed, sorted (spec §1, rule 4). */
  open: CheckRow[];
  /** One row per rule whose results are all passed. */
  passedRules: CheckRow[];
  summary: { passed: number; total: number; lifted: number };
  /** Blocks published with « Non sourcé » (INV-8), as `sources.unsourced` counted them. */
  unsourced: number;
}

export function buildRows(
  t: TFunction,
  run: CheckRun,
  pages: ArchivedPage[],
  blocksOf: (pageId: string) => Block[] | undefined = () => undefined,
): CheckRows {
  // One pass: the results of each rule (in server order), then which rules all passed.
  const byRule = new Map<string, CheckResult[]>();
  for (const result of run.results) {
    const group = byRule.get(result.policy_code);
    if (group === undefined) byRule.set(result.policy_code, [result]);
    else group.push(result);
  }
  const passedCodes = new Set(
    [...byRule]
      .filter(([, group]) => group.every((r) => displayOutcome(r) === "passed"))
      .map(([code]) => code),
  );
  const pageByNumber = new Map(pages.map((page) => [page.number, page]));
  const row = (result: CheckResult, whole: boolean): CheckRow => {
    const outcome = displayOutcome(result);
    const severity = severityOf(result);
    const rule = RULES[result.policy_code];
    return {
      result,
      outcome,
      severity,
      ruleName: t(
        rule === undefined ? "publication.checks.ruleUnknown" : `publication.rules.${rule}.name`,
      ),
      severityLabel: t(`publication.checks.severity.${severity}`),
      targetLabel: whole ? t("publication.checks.target.request") : targetLabel(t, result.target),
      fix: fixMessage(t, { result, outcome }),
      link: whole ? null : linkOf(t, result, pageByNumber, blocksOf),
    };
  };
  const rank = (item: CheckRow) => [
    SEVERITY_ORDER.indexOf(item.severity),
    OUTCOME_ORDER.indexOf(item.outcome),
  ];
  const open = run.results
    .filter((result) => !passedCodes.has(result.policy_code))
    .map((result) => row(result, false))
    .map((item, index) => ({ item, index }))
    .sort((a, b) => {
      const [sa = 0, oa = 0] = rank(a.item);
      const [sb = 0, ob = 0] = rank(b.item);
      return sa - sb || oa - ob || a.index - b.index;
    })
    .map(({ item }) => item);
  const passedRules = [...passedCodes].flatMap((code) => {
    const first = byRule.get(code)?.[0];
    return first === undefined ? [] : [row(first, true)];
  });
  const unsourced = run.results
    .filter((result) => result.policy_code === "sources.unsourced")
    .reduce((most, result) => Math.max(most, safeDetails(result).unsourcedBlocks), 0);
  return {
    open,
    passedRules,
    summary: {
      passed: passedRules.length,
      total: byRule.size,
      lifted: run.results.filter((result) => displayOutcome(result) === "lifted").length,
    },
    unsourced,
  };
}

/** Archived pages named by the block results of a campaign: the blocks its links may use. */
export function blockPages(run: CheckRun | null, pages: ArchivedPage[]): string[] {
  if (run === null) return [];
  const numbers = new Set(
    run.results
      .filter((result) => result.target.type === "block" && displayOutcome(result) !== "passed")
      .map((result) => result.target.page_number),
  );
  return pages.filter((page) => numbers.has(page.number)).map((page) => page.id);
}

/** Blocking results not passed, a doubt lifted apart: the points still to correct (spec §1, rule 7). */
export function toCorrect(run: CheckRun | null): number {
  if (run === null) return 0;
  return run.results.filter((result) => {
    const outcome = displayOutcome(result);
    return severityOf(result) === "blocking" && outcome !== "passed" && outcome !== "lifted";
  }).length;
}

export type ChecksView = "none" | "running" | "results" | "noRun";

/** What the section shows for the request (spec §1); "none": no section. */
export function checksView(record: RequestRecord | undefined): ChecksView {
  if (record === undefined) return "none";
  const finished = record.last_check_run !== null && record.last_check_run.finished_at !== null;
  switch (record.state) {
    case "authorized":
    case "checking":
      return "running";
    case "needs_correction":
    case "ready":
    case "rejected":
      return finished ? "results" : "noRun";
    case "cancelled":
      return finished ? "results" : "none";
  }
  return "none";
}
