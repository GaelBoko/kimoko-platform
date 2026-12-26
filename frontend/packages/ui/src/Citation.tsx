import { defaultLanguage, type Language } from "@kimoko/i18n";

import { CopyButton } from "./CopyButton";
import { words } from "./trust";

export interface PublicReference {
  /** Public identifier of the page (H-18). */
  identifier: string;
  permalink: string;
  /** The same citation for reference management software. */
  exports: readonly { label: string; href: string; filename: string }[];
}

/**
 * Stable citation of an archived page (H-18) and the button that copies it. With `published`, the
 * page is on the portal: the copy carries its permanent link, and the export formats follow.
 */
export function Citation({
  identifier,
  published,
  lang = defaultLanguage,
}: {
  identifier: string;
  published?: PublicReference;
  lang?: Language;
}) {
  const t = words(lang);
  if (published === undefined) {
    return (
      <p className="flex flex-wrap items-center gap-3">
        <code className="[overflow-wrap:anywhere] select-all">{identifier}</code>
        <CopyButton value={identifier} copied={t.copied} failed={t.copyFailed}>
          {t.cite}
        </CopyButton>
      </p>
    );
  }
  return (
    <div className="grid gap-2">
      <p className="m-0 font-serif [overflow-wrap:anywhere] select-all">{identifier}</p>
      <code className="text-sm [overflow-wrap:anywhere] text-muted">{published.identifier}</code>
      <CopyButton
        value={`${identifier}. ${published.permalink}`}
        copied={t.citationCopied}
        failed={t.citationFailed}
        variant="primary"
      >
        {t.copyCitation}
      </CopyButton>
      <p className="m-0">{t.exports}</p>
      <ul className="m-0 flex list-none flex-wrap gap-x-4 p-0">
        {published.exports.map(({ label, href, filename }) => (
          <li key={label}>
            <a
              className="inline-flex min-h-11 min-w-11 items-center"
              href={href}
              download={filename}
            >
              {label}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
