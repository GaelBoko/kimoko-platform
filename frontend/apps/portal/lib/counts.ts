import { fill, language, messages } from "../app/i18n";

const plural = new Intl.PluralRules(language);
const count = new Intl.NumberFormat(language);

/** "17 pages publiées". */
export function publishedPages(total: number): string {
  const t = messages.portal.publications;
  const text = plural.select(total) === "one" ? t.pages_one : t.pages_other;
  return fill(text, { count: count.format(total) });
}
