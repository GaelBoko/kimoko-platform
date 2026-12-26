// The words of a search, found again in the page it opens (P9). The API gives no highlights: the
// text is read here, the images and scanned PDFs through the positions of their words (ADR 0076).
import type { PageBlock, SearchHit } from "./api";
import { pagePath, type SearchParams, single, withQuery } from "./links";
import { MAX_QUERY } from "./search";
import { snippetSegments } from "./snippet";

const MAX_FORMS = 1000;
/** The anchor of the first passage. */
export const PASSAGE = "passage";

const WORDS = /[\p{L}\p{N}][\p{L}\p{M}\p{N}]*/gu;
// Tags, whose quoted attributes may hold a `>`, then entities, then words.
const HTML_PARTS = /<(?:"[^"]*"|'[^']*'|[^'">])*>|&#?\w+;|[\p{L}\p{N}][\p{L}\p{M}\p{N}]*/gu;

// Letters without a decomposition, written as the `unaccent` of the search does.
const PLAIN: Record<string, string> = { œ: "oe", æ: "ae", ɔ: "o", ɛ: "e", ŋ: "n" };
// The words that the search ignores (`french.stop` of PostgreSQL, those without an accent, as it
// removes the accents first), and its operator `or`.
const IGNORED = new Set(
  (
    "au aux avec ce ces dans de des du elle en et eux il je la le leur lui ma mais me mes moi mon " +
    "ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un " +
    "une vos votre vous suis es est sommes sont serai seras sera serons serez seront serais " +
    "serait serions seriez seraient fus fut furent sois soit soyons soyez soient fusse fusses " +
    "fussions fussiez fussent ayant ayante ayantes ayants eu eue eues eus ai as avons avez ont " +
    "aurai auras aura aurons aurez auront aurais aurait aurions auriez auraient avais avait " +
    "avions aviez avaient eut eurent aie aies ait ayons ayez aient eusse eusses eussions " +
    "eussiez eussent or"
  ).split(" "),
);

/** A word without case or accents. */
const fold = (word: string) =>
  word
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[œæɔɛŋ]/g, (letter) => PLAIN[letter] ?? letter);

/** The words worth a mark: a lone letter would be marked everywhere. */
const wordsOf = (text: string) =>
  [...text.matchAll(WORDS)]
    .map(([word]) => fold(word))
    .filter((word) => !IGNORED.has(word) && !/^\p{L}$/u.test(word));

/** The words typed, without those that the search excludes (`-word`, `-"some words"`). */
const typedWords = (q: string) => wordsOf(q.replace(/(^|\s)-(?:"[^"]*"?|\S+)/g, " "));

export interface Wanted {
  /** As it was typed: the only form that is shown. */
  q: string;
  words: ReadonlySet<string>;
}

/** The words that the address asks to highlight, `null` if there is none. */
export function readWanted(query: Awaited<SearchParams>): Wanted | null {
  const q = single(query.q)?.trim() ?? "";
  const forms = single(query.formes) ?? "";
  if ([...q].length > MAX_QUERY || forms.length > MAX_FORMS) return null;
  const typed = typedWords(q);
  return typed.length === 0 ? null : { q, words: new Set([...typed, ...wordsOf(forms)]) };
}

/** The page of a result, with the words typed and the other forms marked in the excerpt. */
export function foundPagePath({ publication, number, snippet }: SearchHit, q: string): string {
  const typed = new Set(typedWords(q));
  const marked = snippetSegments(snippet).flatMap(({ text, mark }) => (mark ? wordsOf(text) : []));
  const forms = [...new Set(marked)].filter((word) => !typed.has(word)).join(" ");
  return withQuery(pagePath(publication.org.slug, publication.slug, number), {
    q,
    formes: forms === "" || forms.length > MAX_FORMS ? undefined : forms,
  });
}

/** Marks the words in the text of a block. Its tags and entities are left as they are. */
function markHtml(html: string, words: Wanted["words"]) {
  let count = 0;
  const marked = html.replace(HTML_PARTS, (part) => {
    if (part.startsWith("<") || part.startsWith("&") || !words.has(fold(part))) return part;
    count += 1;
    return `<mark>${part}</mark>`;
  });
  return { html: marked, count };
}

/** Left, top, right and bottom, in pixels of the image that was read (ADR 0041). */
type Box = readonly [number, number, number, number];
export interface ReadPage {
  page: number;
  width: number;
  height: number;
  boxes: Box[];
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;
const records = (value: unknown) => (Array.isArray(value) ? value.filter(isRecord) : []);
const size = (value: unknown) => (typeof value === "number" && value > 0 ? value : null);
const isBox = (value: unknown): value is Box =>
  Array.isArray(value) && value.length === 4 && value.every(Number.isFinite);

/**
 * Where the words are in the pages read by recognition, by position of the block (ADR 0068). The
 * contract does not type this answer: what does not have the known shape is left out.
 */
function locate(positions: unknown, words: Wanted["words"]): Map<number, ReadPage[]> {
  const blocks = new Map<number, ReadPage[]>();
  if (!isRecord(positions) || positions.version !== 1) return blocks;
  for (const block of records(positions.blocks)) {
    if (typeof block.position !== "number" || block.unit !== "pixel") continue;
    const pages = records(block.pages).flatMap((read) => {
      const [page, width, height] = [size(read.page), size(read.width), size(read.height)];
      if (page === null || width === null || height === null) return [];
      const boxes = records(read.words).flatMap(({ t, b }) =>
        typeof t === "string" && isBox(b) && wordsOf(t).some((word) => words.has(word)) ? [b] : [],
      );
      return [{ page, width, height, boxes }];
    });
    blocks.set(block.position, pages);
  }
  return blocks;
}

/** What a block shows of the words searched for. */
export interface BlockPassages {
  /** The words, as they were typed. */
  q: string;
  /** Whether the first passage of the page is here. */
  first: boolean;
  /** Its text, with marks. */
  html?: string;
  /** Its image, with a frame around each word. */
  image?: ReadPage;
  /** The pages of its PDF that hold the words; `null` when they cannot be known. */
  pdfPages?: number[] | null;
}
export interface Passages {
  /** The marks and the frames; the pages of a PDF are not counted. */
  count: number;
  inPdf: boolean;
  blocks: Map<number, BlockPassages>;
}

export function findPassages(
  blocks: readonly PageBlock[],
  positions: unknown,
  { q, words }: Wanted,
): Passages {
  const located = locate(positions, words);
  const found: Passages = { count: 0, inPdf: false, blocks: new Map() };
  let firstMark: BlockPassages | undefined;
  let firstPdf: BlockPassages | undefined;
  for (const { position, type, html, media } of blocks) {
    const passages: BlockPassages = { q, first: false };
    const pages = located.get(position);
    let count = 0;
    if (media === null) {
      if (html === null) continue;
      const marked = markHtml(html, words);
      passages.html = marked.html;
      count = marked.count;
    } else if (type === "image") {
      const image = pages?.[0];
      if (image === undefined || image.boxes.length === 0) continue;
      passages.image = image;
      count = image.boxes.length;
    } else {
      passages.pdfPages =
        pages?.filter(({ boxes }) => boxes.length > 0).map(({ page }) => page) ?? null;
      if (passages.pdfPages !== null && passages.pdfPages.length > 0) {
        found.inPdf = true;
        firstPdf ??= passages;
      }
    }
    if (count > 0) firstMark ??= passages;
    found.count += count;
    found.blocks.set(position, passages);
  }
  const first = firstMark ?? firstPdf;
  if (first !== undefined) {
    first.first = true;
    if (first.html !== undefined) {
      first.html = first.html.replace("<mark>", `<mark id="${PASSAGE}">`);
    }
  }
  return found;
}
