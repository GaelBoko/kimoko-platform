// E9.3: the snippet and the word ranges of a search become text, never HTML.
import { describe, expect, it } from "vitest";

import {
  cut,
  formatPassages,
  markedRanges,
  parsePassages,
  snippetSegments,
} from "../src/features/search/passages";

describe("snippet segments", () => {
  it("cuts the snippet at the marks", () => {
    expect(
      snippetSegments("… le <mark>marché</mark> se tenait <mark>chaque</mark> samedi"),
    ).toEqual([
      { text: "… le ", mark: false },
      { text: "marché", mark: true },
      { text: " se tenait ", mark: false },
      { text: "chaque", mark: true },
      { text: " samedi", mark: false },
    ]);
  });
  it("keeps escaped HTML as text, so that React shows it and never runs it", () => {
    const segments = snippetSegments(
      "&lt;img src=x onerror=alert(1)&gt; <mark>a &amp; b</mark> &#39;",
    );
    expect(segments).toEqual([
      { text: "<img src=x onerror=alert(1)> ", mark: false },
      { text: "a & b", mark: true },
      { text: " '", mark: false },
    ]);
  });
  it("treats any other tag as text", () => {
    expect(snippetSegments("<b>x</b>")).toEqual([{ text: "<b>x</b>", mark: false }]);
  });
});

describe("marked words", () => {
  const text = "Les  marchés se tenaient\nchaque samedi à l'école";
  it("marks words by range, end excluded, blanks of any size", () => {
    expect(markedRanges(text, [{ start: 1, end: 2 }]).map(([a, b]) => text.slice(a, b))).toEqual([
      "marchés",
    ]);
    expect(markedRanges(text, [{ start: 3, end: 5 }]).map(([a, b]) => text.slice(a, b))).toEqual([
      "tenaient\nchaque",
    ]);
  });
  it("ignores empty and out-of-text ranges", () => {
    expect(
      markedRanges(text, [
        { start: 2, end: 2 },
        { start: 90, end: 95 },
      ]),
    ).toEqual([]);
  });
  it("cuts a slice along the marks", () => {
    const marked = markedRanges(text, [{ start: 1, end: 2 }]);
    expect(
      cut(text, 0, text.length, marked)
        .filter((s) => s.mark)
        .map((s) => s.text),
    ).toEqual(["marchés"]);
    expect(
      cut(text, 0, 8, marked)
        .map((s) => s.text)
        .join(""),
    ).toBe(text.slice(0, 8));
    expect(cut(text, 0, 8, marked).some((s) => s.mark)).toBe(true);
  });
});

describe("passages of the URL", () => {
  const block = "0193a000-0000-7000-8000-0000000000b1";
  it("round-trips and drops what is malformed", () => {
    const value = formatPassages([{ block_id: block, word_start: 3, word_end: 5 }]);
    expect(value).toBe(`${block}:3-5`);
    expect(parsePassages(`${value},x:1-2,${block}:5-5,${block}:a-b`)).toEqual([
      { blockId: block, start: 3, end: 5 },
    ]);
    expect(parsePassages(undefined)).toEqual([]);
    expect(formatPassages([])).toBeUndefined();
  });
  it("keeps at most 50", () => {
    const many = Array.from({ length: 80 }, (_, i) => `${block}:${i}-${i + 1}`).join(",");
    expect(parsePassages(many)).toHaveLength(50);
  });
});
