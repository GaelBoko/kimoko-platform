import { fill, messages } from "../app/i18n";
import { PASSAGE, type Passages } from "../lib/highlight";

/** What the search found in the page, above its content. It works without JavaScript. */
export function Found({ q, passages, clear }: { q: string; passages: Passages; clear: string }) {
  const t = messages.portal.page.found;
  const { count, inPdf } = passages;
  let told = fill(t.none, { words: q });
  if (count > 0) told = fill(t.count, { words: q, count });
  else if (inPdf) told = fill(t.onlyPdf, { words: q });
  return (
    <div className="found">
      <p>{told}</p>
      {(count > 0 || inPdf) && <a href={`#${PASSAGE}`}>{t.first}</a>}
      <a href={clear}>{t.remove}</a>
    </div>
  );
}
