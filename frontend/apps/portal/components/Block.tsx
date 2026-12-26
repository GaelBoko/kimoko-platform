import {
  ContentBadges,
  type ContentOrigin,
  type ContentStatus,
  Unsourced,
  type ValidationLevel,
} from "@kimoko/ui";
import { buttonVariants } from "@kimoko/ui/button";

import { fill, language, messages } from "../app/i18n";
import type { PageBlock } from "../lib/api";
import { fullDay } from "../lib/dates";

const t = messages.portal.page;
const string = (value: unknown) => (typeof value === "string" && value !== "" ? value : null);

/** The title of the page is the only `h1`: the highest heading of a block becomes an `h2`, and the
 * others keep their distance to it, so that no level is skipped below the title. */
export function demoteHeadings(html: string): string {
  const levels = [...html.matchAll(/<h([1-6])>/g)].map((tag) => Number(tag[1]));
  const shift = 2 - Math.min(...levels);
  return html.replace(
    /<(\/?)h([1-6])>/g,
    (_tag, slash: string, level: string) => `<${slash}h${Math.min(Number(level) + shift, 6)}>`,
  );
}

function Content({ block, first }: { block: PageBlock; first: boolean }) {
  if (block.media === null) {
    if (block.html === null) return null;
    // Made and cleaned by the publisher from a closed list of tags (SECURITY_MODEL.md §13.2).
    return (
      <div className="prose" dangerouslySetInnerHTML={{ __html: demoteHeadings(block.html) }} />
    );
  }
  if (block.type === "image") {
    return (
      <figure>
        <img
          src={block.media.light}
          alt={block.caption === null ? t.imageUndescribed : t.image}
          loading={first ? "eager" : "lazy"}
        />
        {block.caption !== null && <figcaption>{block.caption}</figcaption>}
      </figure>
    );
  }
  return (
    <div className="file">
      <a className={buttonVariants()} href={block.media.light}>
        {t.openPdf}
      </a>
      {block.caption !== null && <span>{block.caption}</span>}
    </div>
  );
}

function validation({ validated_by: name, validated_at: at }: PageBlock["trust"]): string | null {
  const date = at === null ? null : fullDay(at);
  if (name !== null && date !== null) return fill(t.validatedByOn, { name, date });
  if (name !== null) return fill(t.validatedBy, { name });
  return date === null ? null : fill(t.validatedOn, { date });
}

/** The sources that can be told. The API types them loosely (`API_SPECIFICATION.md` §10.2). */
function sources(block: PageBlock): string[] {
  const told = block.sources.flatMap((source) => {
    const type = string(source.type_label);
    const reference = string(source.reference);
    if (type !== null && reference !== null) return [fill(t.source, { type, reference })];
    return reference ?? type ?? [];
  });
  return told.length > 0 ? [...new Set(told)] : [t.sourceHidden];
}

export function Block({ block, first }: { block: PageBlock; first: boolean }) {
  const { trust } = block;
  const validated = validation(trust);
  const labels = new Set(block.attribution_labels.flatMap((label) => string(label.label) ?? []));
  return (
    <section className="block" lang={block.language ?? undefined}>
      <Content block={block} first={first} />
      <div className="trust" lang={language}>
        <ContentBadges
          status={trust.status as ContentStatus}
          origin={trust.origin as ContentOrigin}
          validation={trust.validation_level as ValidationLevel}
        />
        {validated !== null && <p>{validated}</p>}
        {block.unsourced ? (
          <p>
            <Unsourced />
          </p>
        ) : (
          sources(block).map((source) => <p key={source}>{source}</p>)
        )}
        {[...labels].map((label) => (
          <p key={label}>{label}</p>
        ))}
      </div>
    </section>
  );
}
