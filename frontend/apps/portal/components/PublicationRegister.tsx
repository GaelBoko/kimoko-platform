import { fill, language, messages } from "../app/i18n";
import type { PublicationSummary, Sort } from "../lib/api";
import { documentDate, documentYear, folioDate } from "../lib/dates";
import { organizationPath, publicationPath } from "../lib/links";

const plural = new Intl.PluralRules(language);
const count = new Intl.NumberFormat(language);

function pages(total: number): string {
  const t = messages.portal.publications;
  const text = plural.select(total) === "one" ? t.pages_one : t.pages_other;
  return fill(text, { count: count.format(total) });
}

/** The margin shows what the list is sorted by: the date of publication, or of the document. */
function Folio({ publication, sort }: { publication: PublicationSummary; sort: Sort }) {
  if (sort === "date") {
    const year = documentYear(publication.date);
    return (
      <div className="folio">
        {year === null ? messages.portal.publications.undatedShort : <b className="year">{year}</b>}
      </div>
    );
  }
  const { day, month } = folioDate(publication.published_at);
  return (
    <time className="folio" dateTime={publication.published_at}>
      <b>{day}</b> {month}
    </time>
  );
}

export function PublicationRegister({
  items,
  sort = "recent",
  showOrganization = false,
}: {
  items: readonly PublicationSummary[];
  sort?: Sort;
  showOrganization?: boolean;
}) {
  const t = messages.portal.publications;
  return (
    <ol className="register">
      {items.map((item) => {
        const date = documentDate(item.date);
        return (
          <li key={`${item.org.slug}/${item.slug}`}>
            <Folio publication={item} sort={sort} />
            <article className="entry">
              <h3>
                <a href={publicationPath(item.org.slug, item.slug)}>{item.title}</a>
              </h3>
              {item.description && <p className="summary">{item.description}</p>}
              <p className="facts">
                {showOrganization && <a href={organizationPath(item.org.slug)}>{item.org.name}</a>}
                {item.doc_type && <span>{item.doc_type}</span>}
                <span>{date === null ? t.undated : fill(t.document, { date })}</span>
                <span>{pages(item.public_page_count)}</span>
              </p>
            </article>
          </li>
        );
      })}
    </ol>
  );
}
