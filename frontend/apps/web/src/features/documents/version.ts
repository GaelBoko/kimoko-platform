import type { components } from "@kimoko/api-private";

/** A page as read, with the `ETag` the next write must present (API-03). */
export interface Version {
  record: components["schemas"]["PageDetailOut"];
  etag: string;
}
