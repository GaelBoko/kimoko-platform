/** A piece of an excerpt, and whether the search found it. */
export interface Segment {
  text: string;
  mark: boolean;
}

// The five characters that the API escapes (`public_api/snippet.py`).
const ENTITIES: Record<string, string> = {
  "&amp;": "&",
  "&lt;": "<",
  "&gt;": ">",
  "&quot;": '"',
  "&#x27;": "'",
};

/**
 * The excerpt of a result, cut into text. It is never injected as HTML: `<mark>` is the only tag
 * that is read, anything else is shown as the text it is.
 */
export function snippetSegments(snippet: string): Segment[] {
  const segments: Segment[] = [];
  let mark = false;
  for (const part of snippet.split(/(<\/?mark>)/)) {
    if (part === "<mark>") mark = true;
    else if (part === "</mark>") mark = false;
    else if (part !== "") {
      const text = part.replace(/&(?:amp|lt|gt|quot|#x27);/g, (found) => ENTITIES[found] ?? found);
      segments.push({ text, mark });
    }
  }
  return segments;
}
