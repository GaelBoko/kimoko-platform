// Search hits in text (E9.3). The API gives word ranges (words split on whitespace, end
// excluded) of a block's text and an HTML snippet that holds `<mark>` only. Neither is ever
// injected as HTML: both become plain segments that React renders as text.

export interface Segment {
  text: string;
  mark: boolean;
}

/** Word range of one block: `end` is excluded (API_SPECIFICATION.md §9.10). */
export interface Passage {
  blockId: string;
  start: number;
  end: number;
}

/** Characters range `[from, to)` of a text. */
export type CharRange = readonly [number, number];

const MAX_PASSAGES = 50;
const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };

function decode(text: string): string {
  return text.replace(
    /&(?:#(\d+)|#x([0-9a-f]+)|(amp|lt|gt|quot|apos));/gi,
    (whole, dec, hex, name) => {
      if (name !== undefined) return ENTITIES[String(name).toLowerCase()] ?? whole;
      const code = dec !== undefined ? Number(dec) : parseInt(String(hex), 16);
      return Number.isInteger(code) && code > 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : whole;
    },
  );
}

/** The snippet cut into text and `<mark>` segments. Any other tag stays text. */
export function snippetSegments(snippet: string): Segment[] {
  const segments: Segment[] = [];
  let mark = false;
  for (const part of snippet.split(/(<\/?mark>)/)) {
    if (part === "<mark>") mark = true;
    else if (part === "</mark>") mark = false;
    else if (part !== "") segments.push({ text: decode(part), mark });
  }
  return segments;
}

/** Characters ranges of the words `[start, end)` of each range, neighbours merged. */
export function markedRanges(
  text: string,
  ranges: readonly { start: number; end: number }[],
): CharRange[] {
  const wanted = ranges.filter((range) => range.end > range.start && range.start >= 0);
  if (wanted.length === 0) return [];
  const found = new Map<number, CharRange>();
  let index = 0;
  for (const word of text.matchAll(/\S+/g)) {
    if (wanted.some((range) => index >= range.start && index < range.end)) {
      const from = word.index;
      found.set(index, [from, from + word[0].length]);
    }
    index += 1;
  }
  const merged: CharRange[] = [];
  let previous = -2;
  for (const [position, range] of [...found].sort((a, b) => a[0] - b[0])) {
    const last = merged[merged.length - 1];
    // Consecutive words are one mark, the blank between them included.
    if (last !== undefined && position === previous + 1)
      merged[merged.length - 1] = [last[0], range[1]];
    else merged.push(range);
    previous = position;
  }
  return merged;
}

/** `text[from, to)` cut along the marked ranges. */
export function cut(
  text: string,
  from: number,
  to: number,
  marked: readonly CharRange[],
): Segment[] {
  const segments: Segment[] = [];
  let cursor = from;
  for (const [start, end] of marked) {
    if (end <= cursor || start >= to) continue;
    const s = Math.max(start, cursor);
    const e = Math.min(end, to);
    if (s > cursor) segments.push({ text: text.slice(cursor, s), mark: false });
    segments.push({ text: text.slice(s, e), mark: true });
    cursor = e;
  }
  if (cursor < to) segments.push({ text: text.slice(cursor, to), mark: false });
  return segments;
}

/** Passages of the URL (`hl=<block>:<start>-<end>,…`); malformed items are dropped. */
export function parsePassages(value: string | undefined): Passage[] {
  if (value === undefined) return [];
  const passages: Passage[] = [];
  for (const item of value.split(",")) {
    const found = /^([0-9a-f-]{8,64}):(\d{1,7})-(\d{1,7})$/i.exec(item);
    if (found === null) continue;
    const start = Number(found[2]);
    const end = Number(found[3]);
    if (end > start) passages.push({ blockId: String(found[1]), start, end });
    if (passages.length === MAX_PASSAGES) break;
  }
  return passages;
}

export function formatPassages(
  highlights: readonly { block_id: string; word_start: number; word_end: number }[],
): string | undefined {
  const value = highlights
    .slice(0, MAX_PASSAGES)
    .map((item) => `${item.block_id}:${item.word_start}-${item.word_end}`)
    .join(",");
  return value === "" ? undefined : value;
}
