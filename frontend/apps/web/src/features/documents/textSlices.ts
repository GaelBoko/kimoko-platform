// A recognised text can reach 500 000 characters in one block, without pagination (E6.5): it is
// shown a slice at a time, never whole.

/** Characters added each time the reader asks for more. */
export const SLICE_SIZE = 5000;
/** How far back a slice looks for a space, so that it does not cut a word. */
const WORD_REACH = 200;

/** End of the slice that starts at `from`: after SLICE_SIZE characters, at a word boundary. */
export function sliceEnd(text: string, from: number): number {
  const wanted = from + SLICE_SIZE;
  if (wanted >= text.length) return text.length;
  for (let index = wanted; index > wanted - WORD_REACH && index > from; index -= 1) {
    if (/\s/.test(text.charAt(index - 1))) return index;
  }
  return wanted;
}

/** The first `count` slices of the text. */
export function slicesOf(text: string, count: number): string[] {
  const slices: string[] = [];
  let from = 0;
  while (slices.length < count && from < text.length) {
    const end = sliceEnd(text, from);
    slices.push(text.slice(from, end));
    from = end;
  }
  return slices;
}

/** Bounds `[from, to)` of the first `count` slices. */
export function sliceBounds(text: string, count: number): [number, number][] {
  const bounds: [number, number][] = [];
  let from = 0;
  while (bounds.length < count && from < text.length) {
    const end = sliceEnd(text, from);
    bounds.push([from, end]);
    from = end;
  }
  return bounds;
}

/** How many slices show the character at `index` (1 when there is none). */
export function slicesUpTo(text: string, index: number | undefined): number {
  if (index === undefined) return 1;
  let count = 1;
  let end = sliceEnd(text, 0);
  while (end <= index && end < text.length) {
    end = sliceEnd(text, end);
    count += 1;
  }
  return count;
}
