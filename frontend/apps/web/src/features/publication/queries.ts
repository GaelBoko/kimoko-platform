// Reads of the publication screen. Rights are the API's: nothing is filtered here (INV-4).
import type { components, PrivateApiClient } from "@kimoko/api-private";
import { queryOptions, useQuery } from "@tanstack/react-query";

import { ApiError, codeOf } from "../../api/client";
import { useSession } from "../session/SessionProvider";
import { POLL_MS } from "./constants";

export type RequestRecord = components["schemas"]["PublicationRequestOut"];
export type ArchivedPage = components["schemas"]["PageOut"];
export type Block = components["schemas"]["BlockOut"];

/** A request as read, with the `ETag` a `PATCH` must present (API-03). */
export interface RequestVersion {
  record: RequestRecord;
  etag: string;
}

export const requestKey = (org: string | null, id: string | undefined) => [
  "publication-request",
  org,
  id,
];
export const latestKey = (org: string | null, documentId: string) => [
  "publication-latest",
  org,
  documentId,
];

/** Same key as the document screen: one read for both. */
export function useDocument(documentId: string) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: ["document", activeOrganizationId, documentId],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/documents/{document_id}", {
        params: { path: { document_id: documentId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
}

/** The states the platform leaves by itself: after `ready`, it publishes. */
const MOVING = ["authorized", "checking", "ready"];

/** The request; read again while the platform works on it, and only online. */
export function useRequest(requestId: string | undefined, online: boolean) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: requestKey(activeOrganizationId, requestId),
    enabled: activeOrganizationId !== null && requestId !== undefined,
    queryFn: async (): Promise<RequestVersion> => {
      const { data, error, response } = await api.GET("/api/v1/publication-requests/{request_id}", {
        params: { path: { request_id: requestId ?? "" } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
    refetchInterval: (query) => {
      const state = query.state.data?.record.state;
      return online && state !== undefined && MOVING.includes(state) ? POLL_MS : false;
    },
  });
}

/** Every archived page of the document, by number: only they can be published (INV-3). */
export function useArchivedPages(documentId: string, enabled: boolean) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: ["publication-pages", activeOrganizationId, documentId],
    enabled: activeOrganizationId !== null && enabled,
    queryFn: async () => {
      const items: ArchivedPage[] = [];
      const read = async (cursor: string | null) => {
        const { data, error, response } = await api.GET("/api/v1/documents/{document_id}/pages", {
          params: {
            path: { document_id: documentId },
            query: { state: "archived", limit: 200, ...(cursor !== null && { cursor }) },
          },
        });
        if (data === undefined) throw new ApiError(response.status, codeOf(error));
        return data;
      };
      let listing = await read(null);
      items.push(...listing.items);
      while (listing.next_cursor !== null) {
        listing = await read(listing.next_cursor);
        items.push(...listing.items);
      }
      return items.filter((page) => page.state === "archived");
    },
  });
}

/** Blocks of a page: one definition for the row that opens it and the box that needs them. */
export function pageBlocksQuery(api: PrivateApiClient, org: string | null, pageId: string) {
  return queryOptions({
    queryKey: ["publication-page-blocks", org, pageId],
    queryFn: async (): Promise<Block[]> => {
      const { data, error, response } = await api.GET("/api/v1/pages/{page_id}", {
        params: { path: { page_id: pageId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.blocks;
    },
  });
}

/** Blocks of a page, read only when the author opens it. */
export function usePageBlocks(pageId: string, enabled: boolean) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    ...pageBlocksQuery(api, activeOrganizationId, pageId),
    enabled: activeOrganizationId !== null && enabled,
  });
}

/** The latest request of the document, if the caller has one. */
export function useLatestRequest(documentId: string) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: latestKey(activeOrganizationId, documentId),
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/publication-requests", {
        params: { query: { document_id: documentId, limit: 1 } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items[0] ?? null;
    },
  });
}
