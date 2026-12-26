/** Addresses of the portal. `/p/…` is also written by the API and OAI-PMH: never change it. */
export const organizationPath = (org: string) => `/o/${encodeURIComponent(org)}`;
export const publicationPath = (org: string, slug: string) =>
  `/p/${encodeURIComponent(org)}/${encodeURIComponent(slug)}`;
export const pagePath = (org: string, slug: string, number: number) =>
  `${publicationPath(org, slug)}/${number}`;

/** Files of the public API, which the browser reads on the same domain. */
export const citationFile = (org: string, slug: string, number: number, format: string) =>
  `/public/v1/cite/${encodeURIComponent(org)}/${encodeURIComponent(slug)}/${number}?format=${format}`;
export const pageFile = (org: string, slug: string, number: number) =>
  `/public/v1/publications/${encodeURIComponent(org)}/${encodeURIComponent(slug)}/pages/${number}/files/public_copy`;

/** A path with the parameters that have a value. */
export function withQuery(path: string, values: Record<string, string | undefined>): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(values)) {
    if (value !== undefined) query.set(name, value);
  }
  return query.size === 0 ? path : `${path}?${query.toString()}`;
}

export type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/** One value of the query string; repeated or empty, it is ignored. */
export function single(value: string | string[] | undefined): string | undefined {
  return typeof value === "string" && value !== "" ? value : undefined;
}

/** The number of a page as the permalinks write it, `null` for anything else. */
export function pageNumber(value: string): number | null {
  const number = Number(value);
  return /^[1-9]\d*$/.test(value) && number <= 2_147_483_647 ? number : null;
}
