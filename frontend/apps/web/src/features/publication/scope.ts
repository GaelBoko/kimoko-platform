// What the author chooses to publish, as the screen holds it, and the scope the API receives
// (API_SPECIFICATION.md §9.6). Pure: no request, no React. Boxes say "included"; the API is told
// what is excluded.
import type { components } from "@kimoko/api-private";

type ScopeItem = components["schemas"]["PublicationScopeItemModel"];
type Request = components["schemas"]["PublicationRequestOut"];

export interface ScopeDraft {
  /** "all": the document, minus `excludedPages`. "selection": `selectedPages` only. */
  mode: "all" | "selection";
  includeFuture: boolean;
  excludedPages: readonly string[];
  selectedPages: readonly string[];
  /** Blocks left out of a selected page; only in "selection" (the API has no other way). */
  excludedBlocks: readonly string[];
}

/** A change of the draft, applied to the draft as it is then (a box may answer late). */
export type ScopeUpdate = (draft: ScopeDraft) => ScopeDraft;

export const emptyScope: ScopeDraft = {
  mode: "all",
  includeFuture: true,
  excludedPages: [],
  selectedPages: [],
  excludedBlocks: [],
};

// Lookups by set: the tree asks for every page on each change (several hundred pages).
const sets = new WeakMap<readonly string[], ReadonlySet<string>>();
const setOf = (list: readonly string[]): ReadonlySet<string> => {
  let set = sets.get(list);
  if (set === undefined) {
    set = new Set(list);
    sets.set(list, set);
  }
  return set;
};

const without = (list: readonly string[], ids: readonly string[]) => {
  const out = setOf(ids);
  return list.filter((id) => !out.has(id));
};
const withAll = (list: readonly string[], ids: readonly string[]) => {
  const known = setOf(list);
  return [...list, ...ids.filter((id) => !known.has(id))];
};

/**
 * The scope sent: the document, which the API always wants, then what restricts it. Never a block
 * with `excluded: false` (a page never opened is whole). A selection without a page is sent empty,
 * which the API refuses: the document alone would mean all of it.
 */
export function toScope(draft: ScopeDraft): ScopeItem[] {
  if (draft.mode === "selection" && draft.selectedPages.length === 0) return [];
  const target: ScopeItem = { type: "document", excluded: false };
  if (draft.mode === "all") {
    return [
      target,
      ...draft.excludedPages.map((page_id) => ({ type: "page" as const, page_id, excluded: true })),
    ];
  }
  return [
    target,
    ...draft.selectedPages.map((page_id) => ({ type: "page" as const, page_id, excluded: false })),
    ...draft.excludedBlocks.map((block_id) => ({
      type: "block" as const,
      block_id,
      excluded: true,
    })),
  ];
}

/** Future pages only go with a whole document: a selection never takes them. */
export const includesFuture = (draft: ScopeDraft) => draft.mode === "all" && draft.includeFuture;

/** The draft of a saved request: a page named to be included makes it a selection. */
export function fromRequest(request: Request): ScopeDraft {
  const ids = (type: ScopeItem["type"], excluded: boolean) =>
    request.scope
      .filter((item) => item.type === type && item.excluded === excluded)
      .map((item) => (type === "block" ? item.block_id : item.page_id))
      .filter((id): id is string => typeof id === "string");
  const selected = ids("page", false);
  const all = selected.length === 0;
  return {
    mode: all ? "all" : "selection",
    includeFuture: all ? request.include_future_pages : true,
    excludedPages: all ? ids("page", true) : [],
    selectedPages: selected,
    excludedBlocks: all ? [] : ids("block", true),
  };
}

/** Change of mode: what was included stays included, as far as the loaded pages tell. */
export function switchMode(draft: ScopeDraft, mode: ScopeDraft["mode"], pages: readonly string[]) {
  if (mode === draft.mode) return draft;
  if (mode === "selection") {
    return {
      ...draft,
      mode,
      selectedPages: without(pages, draft.excludedPages),
      excludedPages: [],
    };
  }
  return {
    ...draft,
    mode,
    excludedPages: without(pages, draft.selectedPages),
    selectedPages: [],
    excludedBlocks: [],
  };
}

export function isPageIncluded(draft: ScopeDraft, pageId: string): boolean {
  return draft.mode === "all"
    ? !setOf(draft.excludedPages).has(pageId)
    : setOf(draft.selectedPages).has(pageId);
}

/**
 * Box of a page: `mixed` when it is in but some of its blocks are not. `blocks` are the ids of
 * its includable blocks when known; `partial` is the server's view of a page not opened.
 */
export function pageBox(
  draft: ScopeDraft,
  pageId: string,
  blocks: readonly string[] | null,
  partial: boolean,
): "checked" | "mixed" | "unchecked" {
  if (!isPageIncluded(draft, pageId)) return "unchecked";
  if (draft.mode === "all") return "checked";
  const excluded = setOf(draft.excludedBlocks);
  const left = blocks === null ? partial : blocks.some((id) => excluded.has(id));
  return left ? "mixed" : "checked";
}

/** Tick or untick a page; a page ticked again is whole. */
export function togglePage(
  draft: ScopeDraft,
  pageId: string,
  include: boolean,
  blocks: readonly string[] = [],
): ScopeDraft {
  if (draft.mode === "all") {
    return {
      ...draft,
      excludedPages: include
        ? without(draft.excludedPages, [pageId])
        : withAll(draft.excludedPages, [pageId]),
    };
  }
  return {
    ...draft,
    selectedPages: include
      ? withAll(draft.selectedPages, [pageId])
      : without(draft.selectedPages, [pageId]),
    excludedBlocks: without(draft.excludedBlocks, blocks),
  };
}

/** Tick or untick a block of an opened page (selection). `blocks`: its includable blocks. */
export function toggleBlock(
  draft: ScopeDraft,
  pageId: string,
  blockId: string,
  include: boolean,
  blocks: readonly string[],
): ScopeDraft {
  if (draft.mode !== "selection") return draft;
  if (!setOf(draft.selectedPages).has(pageId)) {
    // A block ticked in a page left out: the page comes in with this block only.
    if (!include) return draft;
    return {
      ...draft,
      selectedPages: [...draft.selectedPages, pageId],
      excludedBlocks: withAll(draft.excludedBlocks, without(blocks, [blockId])),
    };
  }
  const excluded = include
    ? without(draft.excludedBlocks, [blockId])
    : withAll(draft.excludedBlocks, [blockId]);
  // No block left: the page is out, rather than in with nothing.
  const left = setOf(excluded);
  if (blocks.every((id) => left.has(id))) {
    return {
      ...draft,
      selectedPages: without(draft.selectedPages, [pageId]),
      excludedBlocks: without(excluded, blocks),
    };
  }
  return { ...draft, excludedBlocks: excluded };
}

/** "Tout inclure" / "Tout exclure" over the loaded pages. */
export function setAll(draft: ScopeDraft, include: boolean, pages: readonly string[]): ScopeDraft {
  if (draft.mode === "all") return { ...draft, excludedPages: include ? [] : [...pages] };
  return { ...draft, selectedPages: include ? [...pages] : [], excludedBlocks: [] };
}

/**
 * Numbers of the pages a `SCOPE_NOT_ARCHIVED` names, from the loaded ones; null when one is not
 * known (a page withdrawn since): the message then names none.
 */
export function pageNumbers(
  ids: readonly string[],
  pages: readonly { id: string; number: number | null }[],
): number[] | null {
  const numbers: number[] = [];
  for (const id of ids) {
    const number = pages.find((page) => page.id === id)?.number;
    if (number === undefined || number === null) return null;
    numbers.push(number);
  }
  return numbers.length > 0 ? numbers.sort((a, b) => a - b) : null;
}
