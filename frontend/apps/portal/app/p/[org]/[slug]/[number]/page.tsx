import { Citation, SealBadge } from "@kimoko/ui";
import { buttonVariants } from "@kimoko/ui/button";
import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { Block } from "../../../../../components/Block";
import { Breadcrumb } from "../../../../../components/Breadcrumb";
import { Found } from "../../../../../components/Found";
import { Notice } from "../../../../../components/Notice";
import { type PublicPage, readPage, readPositions } from "../../../../../lib/api";
import { documentDate, fullDay } from "../../../../../lib/dates";
import { findPassages, type Passages, readWanted, type Wanted } from "../../../../../lib/highlight";
import {
  citationFile,
  pageFile,
  pageNumber,
  pagePath,
  type SearchParams,
  single,
  withQuery,
} from "../../../../../lib/links";
import { fill, messages } from "../../../../i18n";

type Props = {
  params: Promise<{ org: string; slug: string; number: string }>;
  searchParams: SearchParams;
};

const t = messages.portal.page;
const EXPORTS = [
  { label: "RIS", format: "ris", extension: "ris" },
  { label: "BibTeX", format: "bibtex", extension: "bib" },
  { label: "CSL-JSON", format: "csl-json", extension: "json" },
] as const;

/** Any other writing of a number is not an address of the portal: the API is not asked. */
async function load({ params }: Props) {
  const { org, slug, number } = await params;
  const value = pageNumber(number);
  return value === null
    ? ({ ok: false, failure: "notFound" } as const)
    : readPage(org, slug, value);
}

/** The words of the search that led here. Without positions, the text is still highlighted. */
async function passagesOf(page: PublicPage, wanted: Wanted | null) {
  if (wanted === null || isWithdrawn(page)) return null;
  const { org, slug } = page.publication;
  const positions = page.blocks.some(({ media }) => media !== null)
    ? await readPositions(org.slug, slug, page.number)
    : null;
  return findPassages(page.blocks, positions?.ok ? positions.data : null, wanted);
}

/** The publisher refuses a page without a block: only a withdrawn page has none (H-02). */
const isWithdrawn = (page: PublicPage) =>
  page.withdrawn_notice !== null || page.blocks.length === 0;

const titleOf = (page: PublicPage) =>
  isWithdrawn(page) ? t.withdrawn : (page.title ?? fill(t.untitled, { number: page.number }));

export async function generateMetadata(props: Props): Promise<Metadata> {
  const page = await load(props);
  if (!page.ok) return { title: messages.portal.errors[page.failure].title };
  return {
    title: `${titleOf(page.data)} – ${page.data.publication.title}`,
    alternates: { canonical: page.data.permalink },
  };
}

function Alerts({ page, path }: { page: PublicPage; path: (number: number) => string }) {
  const { erratum, corrects } = page;
  return (
    <>
      {erratum !== null && (
        <p className="alert">
          <strong>{t.corrected}</strong> {t.correctedText}{" "}
          <a href={path(erratum.number)}>{fill(t.readErratum, { number: erratum.number })}</a>
        </p>
      )}
      {corrects !== null && (
        <p className="alert calm">
          {fill(t.corrects, { number: corrects.number })}{" "}
          <a href={path(corrects.number)}>{fill(t.readCorrected, { number: corrects.number })}</a>
        </p>
      )}
      {page.is_partial && !isWithdrawn(page) && (
        <p className="alert calm">
          <strong>{t.excerpt}.</strong> {t.excerptText}
        </p>
      )}
    </>
  );
}

interface ContentProps {
  page: PublicPage;
  path: (number: number) => string;
  wanted: Wanted | null;
  passages: Passages | null;
}

function PageContent({ page, path, wanted, passages }: ContentProps) {
  const date = documentDate(page.date);
  const before = (
    <>
      <Alerts page={page} path={path} />
      {wanted !== null && passages !== null && (
        <Found q={wanted.q} passages={passages} clear={path(page.number)} />
      )}
      <p className="jump">
        <a className={buttonVariants()} href="#citation">
          {t.cite}
        </a>
      </p>
    </>
  );
  if (isWithdrawn(page)) {
    return (
      <>
        {before}
        {page.withdrawn_notice && <p className="alert">{page.withdrawn_notice}</p>}
        <p className="lede">{t.withdrawnText}</p>
      </>
    );
  }
  return (
    <>
      <p className="facts">
        <span>{date === null ? t.undated : fill(t.date, { date })}</span>
        <SealBadge />
        <span>{fill(t.archived, { date: fullDay(page.archived_at) })}</span>
      </p>
      {before}
      {page.blocks.map((block, index) => (
        <Block
          key={block.position}
          block={block}
          first={index === 0}
          passages={passages?.blocks.get(block.position)}
        />
      ))}
    </>
  );
}

function File({ page, href }: { page: PublicPage; href: string }) {
  return (
    <>
      <h2>{t.file}</h2>
      {page.download_allowed ? (
        <>
          <a className={buttonVariants()} href={href}>
            {t.downloadPdf}
          </a>
          {page.public_sha256 !== null && (
            <details>
              <summary>{t.verify}</summary>
              <p>{t.fingerprint}</p>
              <code>{page.public_sha256}</code>
            </details>
          )}
        </>
      ) : (
        <p>{t.viewOnly}</p>
      )}
    </>
  );
}

export default async function PublicPageScreen(props: Props) {
  const result = await load(props);
  const { org, slug, number } = await props.params;
  const query = await props.searchParams;
  if (!result.ok) {
    if (result.failure === "notFound") notFound();
    const words = { q: single(query.q), formes: single(query.formes) };
    const again = withQuery(pagePath(org, slug, Number(number)), words);
    return <Notice kind={result.failure} href={again} />;
  }
  const page = result.data;
  const wanted = readWanted(query);
  const passages = await passagesOf(page, wanted);
  const path = (other: number) => pagePath(org, slug, other);
  const { previous_number: previous, next_number: next } = page.navigation;
  return (
    <>
      <Breadcrumb org={page.publication.org} publication={page.publication} />
      <div className="columns reading">
        <div>
          <article className="sheet">
            <div className="folio">
              {t.folio} <b>{page.number}</b>
            </div>
            <div className="leaf">
              <h1>{titleOf(page)}</h1>
              <PageContent page={page} path={path} wanted={wanted} passages={passages} />
            </div>
          </article>
          {(previous !== null || next !== null) && (
            <nav className="turn" aria-label={t.neighbours}>
              {previous !== null && (
                <a rel="prev" href={path(previous)}>
                  <small>{t.previous}</small> <b>{previous}</b>
                </a>
              )}
              {next !== null && (
                <a rel="next" href={path(next)}>
                  <small>{t.next}</small> <b>{next}</b>
                </a>
              )}
            </nav>
          )}
        </div>
        <aside id="citation" className="reference" aria-label={t.aside} tabIndex={-1}>
          <h2>{t.cite}</h2>
          <Citation
            identifier={page.citation.text}
            published={{
              identifier: page.citation.public_identifier,
              permalink: page.permalink,
              exports: EXPORTS.map(({ label, format, extension }) => ({
                label,
                href: citationFile(org, slug, page.number, format),
                filename: `${slug}-p${page.number}.${extension}`,
              })),
            }}
          />
          {!isWithdrawn(page) && <File page={page} href={pageFile(org, slug, page.number)} />}
        </aside>
      </div>
    </>
  );
}
