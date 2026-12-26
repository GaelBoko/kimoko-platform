import { Button } from "@kimoko/ui/button";

import { messages } from "../app/i18n";
import type { OrganizationBrief } from "../lib/api";
import { MAX_QUERY, type Problem, type Search, searchPath } from "../lib/search";

const ERROR = "search-error";
/** Ties a field to the message below it. */
const invalid = (wrong: boolean) => wrong && { "aria-invalid": true, "aria-describedby": ERROR };

/** The words to look for, and the button that sends them. */
export function SearchField({ q, tooLong = false }: { q?: string | undefined; tooLong?: boolean }) {
  const t = messages.portal.search;
  return (
    <div className="find">
      <label htmlFor="q">{t.label}</label>
      <input
        id="q"
        name="q"
        type="search"
        maxLength={MAX_QUERY}
        defaultValue={q}
        {...invalid(tooLong)}
      />
      <Button type="submit" variant="primary">
        {t.submit}
      </Button>
    </div>
  );
}

/**
 * A plain GET form: it works without JavaScript, and its address can be shared. Without
 * `autoComplete="off"`, the browser would put back the words typed last when the reader goes
 * back, over the results of other words.
 */
export function SearchForm({
  search,
  problem,
  organizations,
}: {
  search: Search;
  problem: Problem | null;
  organizations: readonly OrganizationBrief[];
}) {
  const t = messages.portal.search;
  const { q, org, from, to } = search;
  // The list may be missing or cut: the choice already made is kept.
  const known = org === undefined || organizations.some(({ slug }) => slug === org);
  const choices = known ? organizations : [{ slug: org, name: org }, ...organizations];
  const kept = (["type", "category"] as const).flatMap((name) => {
    const value = search[name];
    return value === undefined ? [] : [{ name, value }];
  });
  return (
    <form className="search" role="search" action="/recherche" autoComplete="off">
      <SearchField q={q} tooLong={problem === "tooLong"} />
      <div className="narrow">
        {choices.length > 0 && (
          <label className="wide">
            {t.organization}
            <select name="org" defaultValue={org ?? ""}>
              <option value="">{t.anyOrganization}</option>
              {choices.map(({ slug, name }) => (
                <option key={slug} value={slug}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          {t.from}
          <input
            name="from"
            inputMode="numeric"
            maxLength={4}
            defaultValue={from}
            {...invalid(problem === "from" || problem === "order")}
          />
        </label>
        <label>
          {t.to}
          <input
            name="to"
            inputMode="numeric"
            maxLength={4}
            defaultValue={to}
            {...invalid(problem === "to" || problem === "order")}
          />
        </label>
        <Button type="submit">{t.apply}</Button>
      </div>
      {problem !== null && (
        <p className="problem" id={ERROR}>
          {t.problems[problem]}
        </p>
      )}
      {kept.length > 0 && (
        <ul className="kept" aria-label={t.kept}>
          {kept.map(({ name, value }) => (
            <li key={name}>
              <input type="hidden" name={name} value={value} />
              <span id={`kept-${name}`}>
                {t[name]} <strong>{value}</strong>
              </span>
              <a
                href={searchPath({ ...search, [name]: undefined })}
                aria-describedby={`kept-${name}`}
              >
                {t.remove}
              </a>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}
