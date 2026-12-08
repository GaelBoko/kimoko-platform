// Plain-text editing of a `text` block until the rich editor arrives: a blank line separates
// paragraphs, a single line break is a `hardBreak`. A document holding anything else (heading,
// list, mark…) is not editable here: saving it would silently drop what the author formatted.

interface Node {
  type: string;
  text?: string;
  content?: Node[];
}

/** ProseMirror document of the closed server schema (SECURITY_MODEL.md §13.1). */
export function textToDoc(text: string): Record<string, unknown> {
  const paragraph = (value: string): Node => {
    const content = value
      .split("\n")
      .flatMap((line, index): Node[] => [
        ...(index > 0 ? [{ type: "hardBreak" }] : []),
        ...(line !== "" ? [{ type: "text", text: line }] : []),
      ]);
    return content.length > 0 ? { type: "paragraph", content } : { type: "paragraph" };
  };
  return { type: "doc", content: text.split("\n\n").map(paragraph) };
}

// The database does not keep the order of the keys: compare with sorted keys.
function canonical(value: unknown): string {
  return JSON.stringify(value, (_, item: unknown) =>
    typeof item === "object" && item !== null && !Array.isArray(item)
      ? Object.fromEntries(Object.entries(item).sort(([a], [b]) => (a < b ? -1 : 1)))
      : item,
  );
}

/** Text to edit, or null when the document would not come back identical after a save. */
export function editableText(doc: unknown): string | null {
  const read = (node: Node): string => {
    if (node.type === "hardBreak") return "\n";
    if (node.type === "text") return node.text ?? "";
    return (node.content ?? []).map(read).join("");
  };
  const text = ((doc as Node | null)?.content ?? []).map(read).join("\n\n");
  return canonical(textToDoc(text)) === canonical(doc) ? text : null;
}
