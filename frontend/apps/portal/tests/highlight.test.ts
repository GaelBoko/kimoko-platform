// The words of a search, found again in a page (P9): pure functions.
import { describe, expect, it } from "vitest";

import type { PageBlock } from "../lib/api";
import { findPassages, readWanted } from "../lib/highlight";
import { block } from "./fixtures";

const wanted = (q: string, formes?: string) =>
  readWanted({ q, ...(formes !== undefined && { formes }) });
const wordsOf = (q: string, formes?: string) => [...(wanted(q, formes)?.words ?? [])];
const media = { light: "/media", thumbnail: null };
const image = (position: number) => block({ position, type: "image", html: null, media });
const pdf = (position: number) => block({ position, type: "pdf", html: null, media });

function find(blocks: PageBlock[], q: string, positions: unknown = null) {
  const words = wanted(q);
  if (words === null) throw new Error("no word");
  return findPassages(blocks, positions, words);
}
/** The text of a block, its marks written `[…]`. */
const marked = (html: string, q: string) =>
  find([block({ html })], q)
    .blocks.get(1)
    ?.html?.replace(/<mark(?: id="passage")?>/g, "[")
    .replaceAll("</mark>", "]");

const word = (t: string, b: unknown = [1, 2, 3, 4]) => ({ t, b, o: 0 });
const read = (position: number, words: unknown[], over = {}) => ({
  position,
  unit: "pixel",
  pages: [{ page: 1, width: 100, height: 200, words, ...over }],
});
const located = (...blocks: unknown[]) => ({ version: 1, blocks });

describe("words of the address", () => {
  it.each([
    ["Marché", ["marche"]],
    ["le marché de la crue", ["marche", "crue"]],
    ["l'eau d’hier mi-temps", ["eau", "hier", "mi", "temps"]],
    ["mɔ́tɛ́mɛ Œuvre", ["moteme", "oeuvre"]],
    ["marche\u0301", ["marche"]],
    ["crue or eau OR pont", ["crue", "eau", "pont"]],
    ["crue -marché", ["crue"]],
    ['crue -"grand marché" eau', ["crue", "eau"]],
    ["grand-marché", ["grand", "marche"]],
    ["y a 5 x", ["5"]],
    ["le de la", []],
    ["-marché", []],
    ["  ", []],
  ])("reads %j", (q, words) => expect(wordsOf(q)).toEqual(words));

  it("adds the other forms, and shows the words as they were typed", () => {
    expect(wordsOf("marché", "marches le")).toEqual(["marche", "marches"]);
    expect(wanted(" Marché ", "marches")?.q).toBe("Marché");
  });

  it("ignores what no link of the portal writes", () => {
    expect(wanted("é".repeat(200))).not.toBeNull();
    expect(wanted("é".repeat(201))).toBeNull();
    expect(wanted("marché", "x".repeat(1001))).toBeNull();
    expect(readWanted({ q: ["marché", "eau"] })).toBeNull();
    expect(readWanted({ formes: "marches" })).toBeNull();
  });
});

describe("text of a block", () => {
  it.each([
    ["<p>Au MARCHÉ, marchand.</p>", "marche", "<p>Au [MARCHÉ], marchand.</p>"],
    ["<p>marche\u0301</p>", "marché", "<p>[marche\u0301]</p>"],
    ["<p>mɔ́tɛ́mɛ</p>", "moteme", "<p>[mɔ́tɛ́mɛ]</p>"],
    ["<p>l'eau l’eau</p>", "eau", "<p>l'[eau] l’[eau]</p>"],
    ["<p>rez-de-marché</p>", "marché", "<p>rez-de-[marché]</p>"],
    ["<p>a &amp; b, amp &#x27;</p>", "amp x27", "<p>a &amp; b, [amp] &#x27;</p>"],
    ["<strong>strong</strong>", "strong", "<strong>[strong]</strong>"],
    ['<a href="/eau?a=>eau">eau</a>', "eau", '<a href="/eau?a=>eau">[eau]</a>'],
    ["<a title='l\"eau>eau'>eau</a>", "eau", "<a title='l\"eau>eau'>[eau]</a>"],
  ])("marks %j for %j", (html, q, result) => expect(marked(html, q)).toBe(result));
});

describe("positions", () => {
  it.each<[string, unknown]>([
    ["nothing", null],
    ["a text", "canari"],
    ["another version", { ...located(read(1, [word("eau")])), version: 2 }],
    ["no list", located("canari", null, { position: 1, unit: "pixel", pages: {} })],
    ["a box of three", located(read(1, [word("eau", [1, 2, 3])]))],
    ["a box of texts", located(read(1, [word("eau", ["1", 2, 3, 4])]))],
    ["not a number", located(read(1, [word("eau", [NaN, 2, 3, 4])]))],
    ["no box", located(read(1, [{ t: "eau" }]))],
    ["no word", located(read(1, [{ t: 5, b: [1, 2, 3, 4] }, null]))],
    ["no width", located(read(1, [word("eau")], { width: 0 }))],
    ["seconds", located({ position: 1, unit: "second", words: [word("eau")] })],
  ])("leaves out %s", (_name, positions) => {
    const found = find([image(1)], "eau", positions);
    expect(found).toEqual({ count: 0, inPdf: false, blocks: new Map() });
  });

  it("matches the words inside what was read as one", () => {
    const found = find([image(1)], "eau", located(read(1, [word("«L’EAU,»"), word("eaux")])));
    expect(found.count).toBe(1);
    expect(found.blocks.get(1)?.image?.boxes).toEqual([[1, 2, 3, 4]]);
  });

  it("tells a PDF without the words from a PDF that was not read", () => {
    const found = find([pdf(1), pdf(2)], "eau", located(read(1, [word("canari")])));
    expect(found.blocks.get(1)?.pdfPages).toEqual([]);
    expect(found.blocks.get(2)?.pdfPages).toBeNull();
    expect(found.inPdf).toBe(false);
  });
});

describe("first passage", () => {
  const text = block({ position: 3, html: "<p>eau, eau</p>" });
  const positions = located(read(1, [word("eau")]), read(2, [word("eau"), word("eau")]));
  const firsts = (blocks: PageBlock[]) => {
    const { count, blocks: found } = find(blocks, "eau", positions);
    return [count, [...found].filter(([, { first }]) => first).map(([position]) => position)];
  };

  it("is a mark or a frame, and a PDF only when it is alone", () => {
    expect(firsts([pdf(1), image(2), text])).toEqual([4, [2]]);
    expect(firsts([pdf(1), text])).toEqual([2, [3]]);
    expect(firsts([pdf(1), block({ position: 3, html: null })])).toEqual([0, [1]]);
    expect(firsts([block({ position: 3, html: "<p>pont</p>" })])).toEqual([0, []]);
  });

  it("has a single anchor", () => {
    const { blocks } = find([text], "eau");
    expect(blocks.get(3)?.html).toBe('<p><mark id="passage">eau</mark>, <mark>eau</mark></p>');
  });
});
