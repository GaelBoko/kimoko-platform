import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { Breadcrumb } from "../../../../components/Breadcrumb";
import { Notice } from "../../../../components/Notice";
import { Orders } from "../../../../components/Orders";
import { Pager } from "../../../../components/Pager";
import { PageRegister } from "../../../../components/PageRegister";
import {
  type components,
  failureOf,
  listPages,
  type Order,
  ORDERS,
  readPublication,
} from "../../../../lib/api";
import { publishedPages } from "../../../../lib/counts";
import { documentDate, fullDay } from "../../../../lib/dates";
import { publicationPath, type SearchParams, single, withQuery } from "../../../../lib/links";
import { isSearchable, searchPath } from "../../../../lib/search";
import { fill, messages } from "../../../i18n";

type Props = { params: Promise<{ org: string; slug: string }>; searchParams: SearchParams };
type Detail = components["schemas"]["PublicationDetail"];

async function load({ params, searchParams }: Props) {
  const { org, slug } = await params;
  const query = await searchParams;
  const cursor = single(query.cursor);
  const order: Order = ORDERS.find((value) => value === query.order) ?? "number";
  const [publication, pages] = await Promise.all([
    readPublication(org, slug),
    listPages(org, slug, order, cursor),
  ]);
  return { org, slug, cursor, order, publication, pages };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { publication, pages } = await load(props);
  const { errors } = messages.portal;
  if (!publication.ok) return { title: errors[publication.failure].title };
  const failure = failureOf(pages);
  if (failure !== null) return { title: errors[failure].title };
  const { title, description } = publication.data;
  return { title, ...(description && { description }) };
}

// The values the application writes (`apps/web`, publication); any other one is shown as it is.
const words = messages.publication.options.licenses;
const LICENSES: Record<string, string> = {
  "CC-BY-4.0": words.ccBy,
  "CC-BY-SA-4.0": words.ccBySa,
  "CC-BY-NC-4.0": words.ccByNc,
  "LicenseRef-all-rights-reserved": words.allRightsReserved,
};

/** A type or a category, leading to the publications that share it. */
function Shared({ name, value }: { name: "type" | "category"; value: string }) {
  return isSearchable(value) ? <a href={searchPath({ [name]: value })}>{value}</a> : value;
}

function Terms({ publication }: { publication: Detail }) {
  const t = messages.portal;
  const { license, expires_at: end, doc_type: type, category } = publication;
  const rows = [
    [
      t.publication.document,
      [
        documentDate(publication.date) ?? t.publications.undated,
        type && <Shared key="type" name="type" value={type} />,
        category && <Shared key="category" name="category" value={category} />,
      ],
    ],
    [
      t.publication.published,
      [
        fullDay(publication.published_at),
        publishedPages(publication.public_page_count),
        end && fill(t.publication.until, { date: fullDay(end) }),
      ],
    ],
    [
      t.publication.rights,
      [
        license ? (LICENSES[license] ?? license) : t.publication.noLicense,
        publication.download_allowed ? t.publication.download : t.publication.viewOnly,
      ],
    ],
  ] as const;
  return (
    <dl className="terms">
      {rows.map(([name, values]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>
            <ul>{values.map((value, index) => value && <li key={index}>{value}</li>)}</ul>
          </dd>
        </div>
      ))}
    </dl>
  );
}

export default async function PublicationPage(props: Props) {
  const { org, slug, cursor, order, publication, pages } = await load(props);
  const address = (value: Order, after?: string) =>
    withQuery(publicationPath(org, slug), {
      order: value === "number" ? undefined : value,
      cursor: after,
    });

  if (!publication.ok && publication.failure === "notFound") notFound();
  if (!publication.ok || !pages.ok) {
    const kind = failureOf(publication, pages) ?? "unavailable";
    return (
      <Notice kind={kind} href={kind === "staleList" ? address(order) : address(order, cursor)} />
    );
  }

  const t = messages.portal.publication;
  const { data } = publication;
  const { items, next_cursor: next } = pages.data;
  return (
    <>
      <Breadcrumb org={data.org} />
      <div className="page-head">
        <h1>{data.title}</h1>
        {data.description && <p className="lede">{data.description}</p>}
        <Terms publication={data} />
      </div>
      <section aria-labelledby="pages">
        <div className="section-top">
          <h2 id="pages">{t.pages}</h2>
          <Orders
            label={t.order}
            by={t.by}
            choices={ORDERS.map((value) => ({ value, text: t[value] }))}
            current={order}
            href={address}
          />
        </div>
        <p className="note">{t.note}</p>
        {items.length === 0 ? (
          <p className="empty">{t.none}</p>
        ) : (
          <PageRegister org={org} slug={slug} order={order} items={items} />
        )}
        <Pager
          next={next === null ? null : { href: address(order, next), label: t.next }}
          first={cursor === undefined ? null : { href: address(order), label: t.first }}
        />
      </section>
    </>
  );
}
