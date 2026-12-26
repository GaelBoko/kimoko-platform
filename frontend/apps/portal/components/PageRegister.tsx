import { fill, messages } from "../app/i18n";
import type { Order, PageSummary } from "../lib/api";
import { documentDate, documentYear } from "../lib/dates";
import { pagePath } from "../lib/links";

/** The margin shows what the list is ordered by: the number of the page, or its year. */
function Folio({ page, order }: { page: PageSummary; order: Order }) {
  const t = messages.portal.page;
  if (order === "number") {
    return (
      <div className="folio">
        {t.folio} <b>{page.number}</b>
      </div>
    );
  }
  const year = documentYear(page.date);
  return <div className="folio">{year === null ? t.undated : <b className="year">{year}</b>}</div>;
}

export function PageRegister({
  org,
  slug,
  order,
  items,
}: {
  org: string;
  slug: string;
  order: Order;
  items: readonly PageSummary[];
}) {
  const t = messages.portal.page;
  return (
    <ol className="register pages">
      {items.map((page) => {
        const date = documentDate(page.date);
        const untitled = fill(t.untitled, { number: page.number });
        return (
          <li key={page.number}>
            <Folio page={page} order={order} />
            <article className="entry">
              <h3>
                <a href={pagePath(org, slug, page.number)}>
                  {page.withdrawn ? t.withdrawn : (page.title ?? untitled)}
                </a>
              </h3>
              <p className="facts">
                {order === "chronology" && <span>{untitled}</span>}
                {page.withdrawn ? (
                  <span>{t.withdrawnShort}</span>
                ) : (
                  <span>{date === null ? t.undated : fill(t.date, { date })}</span>
                )}
                {page.is_partial && !page.withdrawn && <span className="flag">{t.excerpt}</span>}
              </p>
            </article>
            {page.thumbnail !== null && !page.withdrawn && (
              // Decorative: the title beside it says what it shows. Never through the image
              // optimizer, which would keep a copy of a redirection that expires (ADR 0075).
              <img className="thumbnail" src={page.thumbnail} alt="" loading="lazy" />
            )}
          </li>
        );
      })}
    </ol>
  );
}
