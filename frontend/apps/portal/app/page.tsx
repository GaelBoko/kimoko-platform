import type { Metadata } from "next";

import { Notice } from "../components/Notice";
import { Pager } from "../components/Pager";
import { PublicationRegister } from "../components/PublicationRegister";
import { SearchField } from "../components/SearchForm";
import { failureOf, listOrganizations, listPublications } from "../lib/api";
import { organizationPath, type SearchParams, single, withQuery } from "../lib/links";
import { fill, messages } from "./i18n";

type Props = { searchParams: SearchParams };

async function load(searchParams: SearchParams) {
  const query = await searchParams;
  const cursor = single(query.cursor);
  const organizationsCursor = single(query.organizations);
  const [publications, organizations] = await Promise.all([
    listPublications("recent", cursor),
    listOrganizations(organizationsCursor),
  ]);
  return { cursor, organizationsCursor, publications, organizations };
}

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { publications, organizations } = await load(searchParams);
  const failure = failureOf(publications, organizations);
  return failure === null ? {} : { title: messages.portal.errors[failure].title };
}

export default async function HomePage({ searchParams }: Props) {
  const { cursor, organizationsCursor, publications, organizations } = await load(searchParams);
  // Neither list is worth showing alone: the reader would take the missing one for empty.
  if (!publications.ok || !organizations.ok) {
    const kind = failureOf(publications, organizations) ?? "unavailable";
    const retry = withQuery("/", { cursor, organizations: organizationsCursor });
    return <Notice kind={kind} href={kind === "staleList" ? "/" : retry} />;
  }

  const t = messages.portal;
  const { items, next_cursor: next } = publications.data;
  const { items: orgs, next_cursor: nextOrgs } = organizations.data;
  return (
    <>
      <div className="hero">
        <h1>{fill(t.tagline, { app: messages.app.name })}</h1>
        <p>{t.intro}</p>
        <form role="search" action="/recherche" autoComplete="off">
          <SearchField />
        </form>
      </div>
      <div className="columns">
        <section aria-labelledby="publications">
          <div className="section-top">
            <h2 id="publications">{t.publications.recent}</h2>
          </div>
          {items.length === 0 ? (
            <p className="empty">
              {cursor === undefined ? t.publications.none : t.publications.noneHere}
            </p>
          ) : (
            <PublicationRegister items={items} showOrganization />
          )}
          <Pager
            next={
              next === null
                ? null
                : { href: withQuery("/", { cursor: next }), label: t.publications.older }
            }
            first={cursor === undefined ? null : { href: "/", label: t.publications.first }}
          />
        </section>
        {(orgs.length > 0 || organizationsCursor !== undefined) && (
          <section aria-labelledby="organizations">
            <div className="section-top">
              <h2 id="organizations">{t.organizations.title}</h2>
            </div>
            <ul className="organizations">
              {orgs.map((org) => (
                <li key={org.slug}>
                  <a href={organizationPath(org.slug)}>{org.name}</a>
                </li>
              ))}
            </ul>
            {(nextOrgs !== null || organizationsCursor !== undefined) && (
              <p className="more">
                {nextOrgs !== null && (
                  <a href={withQuery("/", { cursor, organizations: nextOrgs })}>
                    {t.organizations.next}
                  </a>
                )}
                {organizationsCursor !== undefined && (
                  <a href={withQuery("/", { cursor })}>{t.organizations.first}</a>
                )}
              </p>
            )}
          </section>
        )}
      </div>
    </>
  );
}
