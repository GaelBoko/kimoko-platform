import { buttonVariants } from "@kimoko/ui/button";
import type { Metadata } from "next";

import { Notice } from "../components/Notice";
import { PublicationRegister } from "../components/PublicationRegister";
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
          {(cursor !== undefined || next !== null) && (
            <p className="more">
              {next !== null && (
                <a className={buttonVariants()} href={withQuery("/", { cursor: next })}>
                  {t.publications.older}
                </a>
              )}
              {cursor !== undefined && (
                <a className={buttonVariants({ variant: "link" })} href="/">
                  {t.publications.first}
                </a>
              )}
            </p>
          )}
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
