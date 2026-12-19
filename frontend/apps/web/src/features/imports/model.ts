// Types of an import: the generated ones (contracts/), never rewritten by hand. The view model
// of the fictitious-data screen (PR #36) is gone since the endpoints exist (E7.3).
import type { components } from "@kimoko/api-private";

export type ImportRecord = components["schemas"]["ImportOut"];
export type ImportPage = components["schemas"]["ImportPageOut"];
export type ImportState = ImportRecord["state"];
export type Sensitivity = components["schemas"]["BlockOut"]["sensitivity"];

/** `import_state`, exact values (E7.2c). */
export const IMPORT_STATES: readonly ImportState[] = [
  "uploaded",
  "scanning",
  "converting",
  "awaiting_review",
  "accepting",
  "accepted",
  "rejected",
  "failed",
];

/** States in which the server is working: the screen asks again (every 2 s). */
export const WORKING_STATES: ReadonlySet<ImportState> = new Set([
  "uploaded",
  "scanning",
  "converting",
  "accepting",
]);

export const POLL_MILLISECONDS = 2000;
