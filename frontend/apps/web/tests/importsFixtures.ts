// Fictitious imports for the import screen (E7.4), until the endpoints of E7.3 exist.
import type { ImportState, ImportView, ReviewPage } from "../src/features/imports/model";

export function reviewPage(index: number, patch: Partial<ReviewPage> = {}): ReviewPage {
  return {
    index,
    thumbnailUrl: null,
    title: `Page fictive ${index}`,
    date: { precision: "undated", start: null, end: null },
    sensitivity: "none",
    reviewed: false,
    ...patch,
  };
}

export function importIn(state: ImportState, patch: Partial<ImportView> = {}): ImportView {
  return {
    state,
    errorCode: null,
    pages: state === "awaiting_review" ? [reviewPage(1), reviewPage(2), reviewPage(3)] : [],
    ...patch,
  };
}
