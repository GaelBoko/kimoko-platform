// Typed client of the public API, built on the schema generated from contracts/openapi-public.json.
// Never write API types by hand (CLAUDE.md §9.3): run `make openapi` after an API change.
import createClient, { type Client, type ClientOptions } from "openapi-fetch";

import type { components, paths } from "./schema";

export type { components, paths };

export type PublicApiClient = Client<paths>;

/** Creates a client of the public API; `baseUrl` is the origin that serves `/public/v1`. */
export function createPublicApiClient(options: ClientOptions = {}): Client<paths> {
  return createClient<paths>(options);
}
