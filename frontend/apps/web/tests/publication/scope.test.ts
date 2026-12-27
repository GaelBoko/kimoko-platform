// E10.5a: the scope as the screen holds it, and the scope the API receives (pure logic).
import { describe, expect, it } from "vitest";

import {
  blankForm,
  bodyOf,
  expiresToIso,
  formOf,
  isoToDay,
} from "../../src/features/publication/mutations";
import {
  emptyScope,
  fromRequest,
  includesFuture,
  pageBox,
  pageNumbers,
  type ScopeDraft,
  setAll,
  switchMode,
  toggleBlock,
  togglePage,
  toScope,
} from "../../src/features/publication/scope";
import { request } from "./fixtures";

const selection: ScopeDraft = { ...emptyScope, mode: "selection" };

describe("scope sent to the API", () => {
  it("whole document: the document, then each page left out", () => {
    const draft = togglePage(emptyScope, "p2", false);
    expect(toScope(draft)).toEqual([
      { type: "document", excluded: false },
      { type: "page", page_id: "p2", excluded: true },
    ]);
    expect(includesFuture(draft)).toBe(true);
    expect(toScope(togglePage(draft, "p2", true))).toEqual([{ type: "document", excluded: false }]);
  });

  it("selection: the document, each page chosen, then each block left out; never a block included", () => {
    let draft = togglePage(selection, "p1", true);
    draft = togglePage(draft, "p3", true);
    draft = toggleBlock(draft, "p1", "b2", false, ["b1", "b2"]);
    const scope = toScope(draft);
    expect(scope).toEqual([
      { type: "document", excluded: false }, // `DOCUMENT_ITEM_REQUIRED` without it
      { type: "page", page_id: "p1", excluded: false },
      { type: "page", page_id: "p3", excluded: false },
      { type: "block", block_id: "b2", excluded: true },
    ]);
    expect(scope.some((item) => item.type === "block" && !item.excluded)).toBe(false);
  });

  it("an empty selection never becomes the whole document", () => {
    expect(toScope(selection)).toEqual([]);
    expect(toScope({ ...selection, excludedBlocks: ["b2"] })).toEqual([]);
  });

  it("selection never takes the future pages", () => {
    const draft = { ...selection, includeFuture: true };
    expect(includesFuture(draft)).toBe(false);
    expect(bodyOf({ ...blankForm, scope: draft }).include_future_pages).toBe(false);
  });

  it("a block ticked in a page left out brings the page with this block only", () => {
    const draft = toggleBlock(selection, "p1", "b1", true, ["b1", "b2", "b3"]);
    expect(draft.selectedPages).toEqual(["p1"]);
    expect(draft.excludedBlocks).toEqual(["b2", "b3"]);
  });

  it("the last block left out takes the page out, rather than in with nothing", () => {
    let draft = togglePage(selection, "p1", true);
    draft = toggleBlock(draft, "p1", "b1", false, ["b1", "b2"]);
    draft = toggleBlock(draft, "p1", "b2", false, ["b1", "b2"]);
    expect(draft.selectedPages).toEqual([]);
    expect(draft.excludedBlocks).toEqual([]);
  });

  it("the page box: checked, mixed (some blocks out), unchecked", () => {
    let draft = togglePage(selection, "p1", true);
    expect(pageBox(draft, "p1", ["b1", "b2"], false)).toBe("checked");
    draft = toggleBlock(draft, "p1", "b1", false, ["b1", "b2"]);
    expect(pageBox(draft, "p1", ["b1", "b2"], false)).toBe("mixed");
    // A mixed page ticked again is whole.
    expect(togglePage(draft, "p1", true, ["b1", "b2"]).excludedBlocks).toEqual([]);
    expect(pageBox(draft, "p2", null, false)).toBe("unchecked");
    // Not read yet: the server's view says it.
    expect(pageBox(togglePage(selection, "p2", true), "p2", null, true)).toBe("mixed");
  });

  it("switching mode keeps what was included among the loaded pages", () => {
    const all = togglePage(emptyScope, "p2", false);
    const chosen = switchMode(all, "selection", ["p1", "p2", "p3"]);
    expect(chosen.selectedPages).toEqual(["p1", "p3"]);
    const back = switchMode(toggleBlock(chosen, "p1", "b1", false, ["b1", "b2"]), "all", [
      "p1",
      "p2",
      "p3",
    ]);
    expect(back.excludedPages).toEqual(["p2"]);
    expect(back.excludedBlocks).toEqual([]);
  });

  it("include all / exclude all", () => {
    expect(setAll(togglePage(emptyScope, "p1", false), true, ["p1"]).excludedPages).toEqual([]);
    expect(setAll(emptyScope, false, ["p1", "p2"]).excludedPages).toEqual(["p1", "p2"]);
    expect(setAll(selection, true, ["p1", "p2"]).selectedPages).toEqual(["p1", "p2"]);
  });
});

describe("scope read back", () => {
  it("a saved selection gives the same scope again", () => {
    const record = request({
      include_future_pages: false,
      scope: [
        { type: "document", excluded: false },
        { type: "page", page_id: "p1", excluded: false },
        { type: "block", block_id: "b2", excluded: true },
      ],
    });
    const draft = fromRequest(record);
    expect(draft.mode).toBe("selection");
    expect(toScope(draft)).toEqual(record.scope);
  });

  it("a saved whole document keeps its pages out and its future pages", () => {
    const record = request({
      include_future_pages: false,
      scope: [
        { type: "document", excluded: false },
        { type: "page", page_id: "p2", excluded: true },
      ],
    });
    const form = formOf(record);
    expect(form.scope).toMatchObject({ mode: "all", includeFuture: false, excludedPages: ["p2"] });
    expect(bodyOf(form).scope).toEqual(record.scope);
  });

  it("a whole document less some blocks keeps them out, with its future pages", () => {
    const record = request({
      include_future_pages: true,
      scope: [
        { type: "document", excluded: false },
        { type: "page", page_id: "p2", excluded: true },
        { type: "block", block_id: "b2", excluded: true },
      ],
    });
    const form = formOf(record);
    expect(form.scope).toMatchObject({ mode: "all", excludedBlocks: ["b2"] });
    expect(bodyOf(form)).toMatchObject({ scope: record.scope, include_future_pages: true });
    // Its blocks are chosen as in a selection.
    const { scope } = form;
    expect(pageBox(scope, "p1", null, true)).toBe("mixed");
    expect(pageBox(scope, "p1", ["b1", "b2"], true)).toBe("mixed");
    expect(toggleBlock(scope, "p1", "b2", true, ["b1", "b2"]).excludedBlocks).toEqual([]);
    expect(togglePage(scope, "p1", true, ["b1", "b2"]).excludedBlocks).toEqual([]);
    expect(toggleBlock(scope, "p1", "b1", false, ["b1", "b2"])).toMatchObject({
      excludedPages: ["p2", "p1"],
      excludedBlocks: [],
    });
    expect(toggleBlock(scope, "p2", "b3", true, ["b3", "b4"])).toMatchObject({
      excludedPages: [],
      excludedBlocks: ["b2", "b4"],
    });
    expect(switchMode(scope, "selection", ["p1", "p2"])).toMatchObject({
      selectedPages: ["p1"],
      excludedBlocks: ["b2"],
    });
  });

  it("a block included alone is never widened to the document", () => {
    const form = formOf(
      request({
        scope: [
          { type: "document", excluded: false },
          { type: "block", block_id: "b1", excluded: false },
        ],
      }),
    );
    expect(form.scope.mode).toBe("selection");
    expect(bodyOf(form)).toMatchObject({ scope: [], include_future_pages: false });
  });

  it("a page both included and left out stays out, as in the API", () => {
    const draft = fromRequest(
      request({
        scope: [
          { type: "document", excluded: false },
          { type: "page", page_id: "p1", excluded: false },
          { type: "page", page_id: "p2", excluded: false },
          { type: "page", page_id: "p2", excluded: true },
        ],
      }),
    );
    expect(draft).toMatchObject({ mode: "selection", selectedPages: ["p1"] });
  });

  it("names the pages a refusal lists, or none when one is unknown", () => {
    const pages = [
      { id: "p1", number: 1 },
      { id: "p4", number: 4 },
    ];
    expect(pageNumbers(["p4", "p1"], pages)).toEqual([1, 4]);
    expect(pageNumbers(["p1", "gone"], pages)).toBeNull();
    expect(pageNumbers([], pages)).toBeNull();
  });
});

describe("options sent", () => {
  it("no licence, no description, no end: null; the end is the start of the local day", () => {
    const body = bodyOf({ ...blankForm, publicTitle: "  Carnets  " });
    expect(body).toMatchObject({
      public_title: "Carnets",
      public_description: null,
      license: null,
      download_terms: "view_only",
      expires_at: null,
    });
    const iso = expiresToIso("2027-03-05");
    expect(iso).toBe(new Date(2027, 2, 5).toISOString());
    expect(isoToDay(iso)).toBe("2027-03-05");
  });
});
