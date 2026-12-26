import { buttonVariants } from "@kimoko/ui/button";
import type { Metadata } from "next";

import { HitRegister } from "../../components/HitRegister";
import { Notice } from "../../components/Notice";
import { Pager } from "../../components/Pager";
import { PublicationRegister } from "../../components/PublicationRegister";
import { SearchForm } from "../../components/SearchForm";
import {
  failureOf,
  listOrganizations,
  listPublications,
  MAX_ORGANIZATIONS,
  searchPages,
} from "../../lib/api";
import { foundPages } from "../../lib/counts";
import { type SearchParams, single } from "../../lib/links";
import {
  firstDay,
  hasFilter,
  lastDay,
  problemOf,
  readSearch,
  type Search,
  searchPath,
} from "../../lib/search";
import { fill, messages } from "../i18n";

type Props = { searchParams: SearchParams };

/** Pages for words; publications for filters alone, as the search of the API needs words. */
async function find(search: Search, cursor: string | undefined) {
  const { q, org, type, category } = search;
  const period = [firstDay(search.from), lastDay(search.to)] as const;
  if (q !== undefined) {
    return { pages: await searchPages(q, cursor, org, type, category, ...period) };
  }
  if (!hasFilter(search)) return null;
  return {
    publications: await listPublications("recent", cursor, org, type, category, ...period),
  };
}

async function load({ searchParams }: Props) {
  const query = await searchParams;
  const search = readSearch(query);
  const cursor = single(query.cursor);
  const problem = problemOf(search);
  const [organizations, found] = await Promise.all([
    listOrganizations(undefined, MAX_ORGANIZATIONS),
    problem === null ? find(search, cursor) : null,
  ]);
  return { search, cursor, problem, organizations, found };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { search, found } = await load(props);
  const t = messages.portal;
  const failure = found && failureOf(found.pages ?? found.publications);
  if (failure) return { title: t.errors[failure].title };
  const subject = search.q ?? search.type ?? search.category;
  return {
    title: subject === undefined ? t.search.title : fill(t.search.tab, { subject }),
    // Results are not content: only the empty form is worth an index.
    ...((search.q !== undefined || hasFilter(search)) && { robots: { index: false } }),
  };
}

export default async function SearchPage(props: Props) {
  const { search, cursor, problem, organizations, found } = await load(props);
  const t = messages.portal.search;
  const list = found && (found.pages ?? found.publications);
  if (list && !list.ok) {
    const kind = failureOf(list) ?? "unavailable";
    return (
      <Notice kind={kind} href={searchPath(search, kind === "staleList" ? undefined : cursor)} />
    );
  }

  const { pages, publications } = found ?? {};
  const next = list?.data.next_cursor ?? null;
  const empty = list?.data.items.length === 0;
  let heading = "";
  if (pages?.ok) heading = foundPages(pages.data.total_estimate);
  if (publications?.ok) {
    heading = empty && cursor === undefined ? t.noPublication : t.publications;
  }
  return (
    <>
      <div className="search-head">
        <h1>{t.title}</h1>
        <SearchForm
          search={search}
          problem={problem}
          // Without the list, the search still works: this is no reason to show an outage.
          organizations={organizations.ok ? organizations.data.items : []}
        />
      </div>
      {list === null && problem === null && <p className="empty">{t.hint}</p>}
      {list?.ok && (
        <section aria-labelledby="results">
          <div className="section-top">
            <h2 id="results">{heading}</h2>
          </div>
          {pages?.ok && !empty && search.q !== undefined && (
            <HitRegister items={pages.data.items} q={search.q} />
          )}
          {publications?.ok && !empty && (
            <PublicationRegister items={publications.data.items} showOrganization />
          )}
          {empty && (
            <p className="empty">
              {cursor !== undefined ? t.noneHere : pages ? t.nonePages : t.nonePublications}
            </p>
          )}
          {empty && search.q !== undefined && hasFilter(search) && cursor === undefined && (
            <p className="more">
              <a className={buttonVariants()} href={searchPath({ q: search.q })}>
                {t.withoutFilters}
              </a>
            </p>
          )}
          <Pager
            next={next === null ? null : { href: searchPath(search, next), label: t.next }}
            first={
              cursor === undefined
                ? null
                : { href: searchPath(search), label: messages.portal.publications.first }
            }
          />
        </section>
      )}
    </>
  );
}
