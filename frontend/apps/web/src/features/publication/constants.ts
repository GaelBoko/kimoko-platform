// Fixed values of the publication screen (E10.5a).

/**
 * Version of the declaration the screen shows and sends (API_SPECIFICATION.md §9.7). Its text is
 * the server's, copied word for word under `publication.declaration.<version>`. The API gives no
 * way to read the version in force: a newer one answers `422 DECLARATION_REQUIRED`.
 */
export const DECLARATION_VERSION = "2026-11";

/**
 * Licences offered, with their i18n key (a value holds dots, which i18next reads as nesting).
 * Hypothesis awaiting Gael (notes.md §3, question 2): this list, and no licence by default.
 */
export const LICENSES = [
  { value: "CC-BY-4.0", key: "ccBy" },
  { value: "CC-BY-SA-4.0", key: "ccBySa" },
  { value: "CC-BY-NC-4.0", key: "ccByNc" },
  { value: "LicenseRef-all-rights-reserved", key: "allRightsReserved" },
] as const;

export const DOWNLOAD_TERMS = ["view_only", "download_allowed"] as const;

/** While the checks run, the request is read again this often (online only). */
export const POLL_MS = 5000;

/** Beyond this many pages the list is folded; the first `FOLDED_SHOWN` stay visible. */
export const FOLD_AFTER = 10;
export const FOLDED_SHOWN = 5;

/** A request in one of these states is over: a new one may be prepared. */
export const FINISHED = ["cancelled", "rejected", "withdrawn", "expired"];

/** States shown with a known label; any other is shown as unknown, never as its code. */
export const STATES = [
  "draft",
  "awaiting_authorization",
  "authorized",
  "checking",
  "needs_correction",
  "rejected",
  "ready",
  "published",
  "suspended",
  "withdrawn",
  "expired",
  "cancelled",
] as const;

/** Blocks never published, shown without a box (INV-12, API-14). */
export const FORCED_OUT = ["sacred", "restricted"];
