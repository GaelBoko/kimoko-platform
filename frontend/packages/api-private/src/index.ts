// Typed client of the private API, built on the schema generated from contracts/openapi-private.json.
// Never write API types by hand (CLAUDE.md §9.3): run `make openapi` after an API change.
import createClient, { type Client, type ClientOptions } from "openapi-fetch";

import type { components, paths } from "./schema";

export type { components, paths };

export type PrivateApiClient = Client<paths>;

/** Creates a client of the private API; `baseUrl` is the origin that serves `/api/v1`. */
export function createPrivateApiClient(options: ClientOptions = {}): Client<paths> {
  return createClient<paths>(options);
}
