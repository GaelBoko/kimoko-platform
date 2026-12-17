// View model of an import, for the screen only. TEMPORARY (E7.4): the import endpoints arrive in
// E7.3; until `make openapi` brings their contract, these shapes are fed by fictitious data
// (tests/importsFixtures.ts). Replace them by the generated types, never extend them by hand.
import type { components } from "@kimoko/api-private";

import type { PageDate } from "../documents/pageDate";

/** `import_state`, exact values (E7.2c). */
export const IMPORT_STATES = [
  "uploaded",
  "scanning",
  "converting",
  "awaiting_review",
  "accepting",
  "accepted",
  "rejected",
  "failed",
] as const;
export type ImportState = (typeof IMPORT_STATES)[number];

export const TERMINAL_STATES: readonly ImportState[] = ["accepted", "rejected", "failed"];

export type Sensitivity = components["schemas"]["BlockOut"]["sensitivity"];

export interface ReviewPage {
  /** Position in the import, from 1. */
  index: number;
  /** URL of the WebP thumbnail; null when it is not available (yet). */
  thumbnailUrl: string | null;
  title: string;
  date: PageDate;
  sensitivity: Sensitivity;
  reviewed: boolean;
}

/** What the reviewer may change on a page: `title`, dates, `sensitivity`, `reviewed`. */
export type ReviewPatch = Pick<ReviewPage, "title" | "date" | "sensitivity" | "reviewed">;

export interface ImportView {
  state: ImportState;
  /** Set when `state` is `failed`. An unknown code is told by a generic message. */
  errorCode: string | null;
  /** Pages to review (`awaiting_review`). */
  pages: ReviewPage[];
  /** Pages archived so far (`accepting`), when known. */
  archived?: number;
  total?: number;
}
