import { buttonVariants } from "@kimoko/ui/button";
import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { Notice } from "../../../components/Notice";
import { PublicationRegister } from "../../../components/PublicationRegister";
import { failureOf, listPublications, readOrganization, type Sort, SORTS } from "../../../lib/api";
import { organizationPath, type SearchParams, single, withQuery } from "../../../lib/links";
import { messages } from "../../i18n";

type Props = { params: Promise<{ org: string }>; searchParams: SearchParams };

async function load({ params, searchParams }: Props) {
  const { org } = await params;
  const query = await searchParams;
  const cursor = single(query.cursor);
  const sort: Sort = SORTS.find((value) => value === query.sort) ?? "recent";
  const [organization, publications] = await Promise.all([
    readOrganization(org),
    listPublications(sort, cursor, org),
  ]);
  return { org, cursor, sort, organization, publications };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { organization, publications } = await load(props);
  if (!organization.ok) return { title: messages.portal.errors[organization.failure].title };
  const failure = failureOf(publications);
  return {
    title: failure === null ? organization.data.name : messages.portal.errors[failure].title,
  };
}

export default async function OrganizationPage(props: Props) {
  const { org, cursor, sort, organization, publications } = await load(props);
  const path = organizationPath(org);
  const address = (value: Sort, after?: string) =>
    withQuery(path, { sort: value === "recent" ? undefined : value, cursor: after });

  if (!organization.ok && organization.failure === "notFound") notFound();
  if (!organization.ok || !publications.ok) {
    const kind = failureOf(organization, publications) ?? "unavailable";
    return (
      <Notice kind={kind} href={kind === "staleList" ? address(sort) : address(sort, cursor)} />
    );
  }

  const t = messages.portal;
  const { items, next_cursor: next } = publications.data;
  return (
    <>
      <div className="page-head">
        <a href="/">{t.organizations.back}</a>
        <p className="kind">{t.organizations.one}</p>
        <h1>{organization.data.name}</h1>
      </div>
      <section aria-labelledby="publications">
        <div className="section-top">
          <h2 id="publications">{t.publications.title}</h2>
          <nav className="sorts" aria-label={t.sort.label}>
            <span aria-hidden="true">{t.sort.by}</span>
            {SORTS.map((value) => (
              <a
                key={value}
                href={address(value)}
                aria-current={value === sort ? "true" : undefined}
              >
                {t.sort[value]}
              </a>
            ))}
          </nav>
        </div>
        {items.length === 0 ? (
          <p className="empty">
            {cursor === undefined ? t.publications.noneFrom : t.publications.noneHere}
          </p>
        ) : (
          <PublicationRegister items={items} sort={sort} />
        )}
        {(cursor !== undefined || next !== null) && (
          <p className="more">
            {next !== null && (
              <a className={buttonVariants()} href={address(sort, next)}>
                {t.publications.next}
              </a>
            )}
            {cursor !== undefined && (
              <a className={buttonVariants({ variant: "link" })} href={address(sort)}>
                {t.publications.first}
              </a>
            )}
          </p>
        )}
      </section>
    </>
  );
}
