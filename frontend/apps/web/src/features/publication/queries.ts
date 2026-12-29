// Reads of the publication screen. Rights are the API's: nothing is filtered here (INV-4).
import type { components, PrivateApiClient } from "@kimoko/api-private";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { ApiError, codeOf } from "../../api/client";
import { useSession } from "../session/SessionProvider";
import { POLL_MS } from "./constants";

export type RequestRecord = components["schemas"]["PublicationRequestOut"];
export type ArchivedPage = components["schemas"]["PageOut"];
export type Block = components["schemas"]["BlockOut"];
export type PublicationSummary = components["schemas"]["PublicationSummaryOut"];
export type Publication = components["schemas"]["PublicationOut"];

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

export const publicationsKey = (org: string | null, documentId: string) => [
  "publications",
  org,
  documentId,
];

/** A publication as read, with the `ETag` a `PATCH` must present (API-03). */
export interface PublicationVersion {
  record: Publication;
  /** "" once its state has changed here: not known until it is read again. */
  etag: string;
}

/** Everything a change of a publication makes stale. Not awaited: the network may hold it. */
export function useRereadPublication(documentId: string) {
  const { activeOrganizationId: org } = useSession();
  const queryClient = useQueryClient();
  return (requestId: string) => {
    for (const queryKey of [
      publicationsKey(org, documentId),
      ["publication", org],
      requestKey(org, requestId),
      latestKey(org, documentId),
    ]) {
      void queryClient.invalidateQueries({ queryKey });
    }
  };
}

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

/** The latest request of the document, if the caller has one (the API lists the author's). */
export function useLatestRequest(documentId: string, enabled = true) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: latestKey(activeOrganizationId, documentId),
    enabled: activeOrganizationId !== null && enabled,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/publication-requests", {
        params: { query: { document_id: documentId, limit: 1 } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items[0] ?? null;
    },
  });
}

/**
 * The publication of the document to show: the active one (published or suspended), else the
 * latest. The API lists them newest first: read on until an active one is found.
 */
export function usePublicationOf(documentId: string) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: publicationsKey(activeOrganizationId, documentId),
    enabled: activeOrganizationId !== null,
    queryFn: async (): Promise<PublicationSummary | null> => {
      let latest: PublicationSummary | null = null;
      let cursor: string | null = null;
      do {
        const listing: components["schemas"]["PublicationListOut"] = await read(cursor);
        const active = listing.items.find(
          (p) => p.state === "published" || p.state === "suspended",
        );
        if (active !== undefined) return active;
        latest ??= listing.items[0] ?? null;
        cursor = listing.next_cursor;
      } while (cursor !== null);
      return latest;
    },
  });

  async function read(cursor: string | null) {
    const { data, error, response } = await api.GET("/api/v1/publications", {
      params: { query: { document_id: documentId, ...(cursor !== null && { cursor }) } },
    });
    if (data === undefined) throw new ApiError(response.status, codeOf(error));
    return data;
  }
}

/** A publication, with the `ETag` a change of its options must present (API-03). */
export function usePublicationDetail(publicationId: string | undefined) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: ["publication", activeOrganizationId, publicationId],
    enabled: activeOrganizationId !== null && publicationId !== undefined,
    queryFn: async (): Promise<PublicationVersion> => {
      const { data, error, response } = await api.GET("/api/v1/publications/{publication_id}", {
        params: { path: { publication_id: publicationId ?? "" } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
  });
}

/** The history event that says when and why, for the states that have a reason. */
const EVENTS: Record<string, string> = { suspended: "SUSPENDED", withdrawn: "WITHDRAWN" };

/** When and why the publication was last suspended or withdrawn; the API may hold the reason back. */
export function usePublicationEvent(publicationId: string | undefined, state: string | undefined) {
  const { api, activeOrganizationId } = useSession();
  const wanted = EVENTS[state ?? ""];
  const enabled = publicationId !== undefined && wanted !== undefined;
  const queryClient = useQueryClient();
  const over = state !== undefined && state !== "suspended";
  useEffect(() => {
    // Forgotten once over, here or elsewhere: another suspension has its own date and reason.
    if (over) {
      queryClient.removeQueries({
        queryKey: ["publication-event", activeOrganizationId, publicationId, EVENTS.suspended],
      });
    }
  }, [over, queryClient, activeOrganizationId, publicationId]);
  const query = useQuery({
    queryKey: ["publication-event", activeOrganizationId, publicationId, wanted],
    enabled: activeOrganizationId !== null && enabled,
    queryFn: async () => {
      let found: { at: string; reason: string | null } | null = null;
      let cursor: string | null = null;
      do {
        // Oldest first (R17): the last one is the one in force.
        const page: components["schemas"]["PublicationHistoryOut"] = await read(cursor);
        for (const entry of page.items) {
          const reason = entry.details.reason;
          if (entry.event === wanted) {
            found = { at: entry.occurred_at, reason: typeof reason === "string" ? reason : null };
          }
        }
        cursor = page.next_cursor;
      } while (cursor !== null);
      return found;
    },
  });
  return { query, wanted: enabled };

  async function read(cursor: string | null) {
    const { data, error, response } = await api.GET(
      "/api/v1/publications/{publication_id}/history",
      {
        params: {
          path: { publication_id: publicationId ?? "" },
          query: { limit: 200, ...(cursor !== null && { cursor }) },
        },
      },
    );
    if (data === undefined) throw new ApiError(response.status, codeOf(error));
    return data;
  }
}
