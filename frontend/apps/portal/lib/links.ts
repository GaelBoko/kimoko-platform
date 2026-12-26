/** Addresses of the portal. `/p/…` is also written by the API and OAI-PMH: never change it. */
export const organizationPath = (org: string) => `/o/${encodeURIComponent(org)}`;
export const publicationPath = (org: string, slug: string) =>
  `/p/${encodeURIComponent(org)}/${encodeURIComponent(slug)}`;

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
