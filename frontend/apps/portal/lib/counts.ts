import { fill, language, messages } from "../app/i18n";

const plural = new Intl.PluralRules(language);
const count = new Intl.NumberFormat(language);

/** "17 pages publiées". */
export function publishedPages(total: number): string {
  const t = messages.portal.publications;
  const text = plural.select(total) === "one" ? t.pages_one : t.pages_other;
  return fill(text, { count: count.format(total) });
}

/** `total_estimate` never counts past it: 1,000 means "1,000 or more" (ADR 0076). */
const ESTIMATE_CAP = 1000;

/** "Environ 64 pages": an estimate, never given as an exact count. */
export function foundPages(estimate: number): string {
  const t = messages.portal.search;
  if (estimate === 0) return t.noPage;
  const text = plural.select(estimate) === "one" ? t.estimate_one : t.estimate_other;
  return fill(estimate >= ESTIMATE_CAP ? t.estimateCap : text, { count: count.format(estimate) });
}
