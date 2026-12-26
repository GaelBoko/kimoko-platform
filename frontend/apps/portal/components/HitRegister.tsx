import { fill, messages } from "../app/i18n";
import type { SearchHit } from "../lib/api";
import { documentDate } from "../lib/dates";
import { foundPagePath } from "../lib/highlight";
import { publicationPath } from "../lib/links";
import { snippetSegments } from "../lib/snippet";

/** The pages found, with the number of each in the margin and the words found in their text. */
export function HitRegister({ items, q }: { items: readonly SearchHit[]; q: string }) {
  const t = messages.portal.page;
  return (
    <ol className="register">
      {items.map((page) => {
        const { org, slug, title } = page.publication;
        const date = documentDate(page.date);
        return (
          <li key={`${org.slug}/${slug}/${page.number}`}>
            <div className="folio">
              {t.folio} <b>{page.number}</b>
            </div>
            <article className="entry">
              <h3>
                <a href={foundPagePath(page, q)}>
                  {page.title ?? fill(t.untitled, { number: page.number })}
                </a>
              </h3>
              <p className="snippet">
                {snippetSegments(page.snippet).map(({ text, mark }, index) =>
                  mark ? <mark key={index}>{text}</mark> : text,
                )}
              </p>
              <p className="facts">
                <a href={publicationPath(org.slug, slug)}>{title}</a>
                <span>{org.name}</span>
                <span>{date === null ? t.undated : fill(t.date, { date })}</span>
              </p>
            </article>
          </li>
        );
      })}
    </ol>
  );
}
