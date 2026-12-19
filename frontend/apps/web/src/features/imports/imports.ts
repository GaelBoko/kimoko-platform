// Requests of the import screens (API_SPECIFICATION.md §9.8, E7.3). Every read is keyed by the
// active organization; the answers of the API are never kept outside TanStack Query.
import type { components } from "@kimoko/api-private";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { type ImportRecord, POLL_MILLISECONDS, WORKING_STATES } from "./model";

export type PageDate = components["schemas"]["PageDateModel"];

/** Refusal of an import request: `pages` lists the page numbers a 422 points at. */
export class ImportError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly field: string | null = null,
    readonly pages: number[] = [],
  ) {
    super(status, code);
  }
}

function refusal(response: Response, body: unknown): ImportError {
  const record = typeof body === "object" && body !== null ? (body as Record<string, unknown>) : {};
  const errors = Array.isArray(record.errors) ? (record.errors as Record<string, unknown>[]) : [];
  const first = errors[0];
  const field = typeof first?.field === "string" ? first.field : null;
  const pages = Array.isArray(record.pages)
    ? record.pages.filter((value): value is number => typeof value === "number")
    : [];
  // A 422 on `file_id` says the file is unknown: its own code names it.
  const code = codeOf(body) === "VALIDATION_ERROR" && field === "file_id" ? "UNKNOWN_FILE" : null;
  return new ImportError(response.status, code ?? codeOf(body), field, pages);
}

export function useImportRecord(importId: string) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: ["import", activeOrganizationId, importId],
    enabled: activeOrganizationId !== null,
    queryFn: async (): Promise<ImportRecord> => {
      const { data, error, response } = await api.GET("/api/v1/imports/{import_id}", {
        params: { path: { import_id: importId } },
      });
      if (data === undefined) throw refusal(response, error);
      return data;
    },
    refetchInterval: (query) =>
      query.state.data !== undefined && WORKING_STATES.has(query.state.data.state)
        ? POLL_MILLISECONDS
        : false,
  });
}

export function useImportPages(importId: string, enabled: boolean) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: ["import-pages", activeOrganizationId, importId],
    enabled: enabled && activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/imports/{import_id}/pages", {
        params: { path: { import_id: importId } },
      });
      if (data === undefined) throw refusal(response, error);
      return data.items;
    },
  });
}

/** Link of 60 s to a thumbnail: asked when the image is shown, never stored. */
export function useImportFileLink(importId: string, fileId: string, enabled: boolean) {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: ["import-file", activeOrganizationId, importId, fileId],
    enabled: enabled && activeOrganizationId !== null,
    staleTime: 45_000,
    gcTime: 60_000,
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await api.GET(
        "/api/v1/imports/{import_id}/files/{file_id}/download-url",
        { params: { path: { import_id: importId, file_id: fileId } } },
      );
      if (data === undefined) throw refusal(response, error);
      return data.url;
    },
  });
}

export type PagePatch = components["schemas"]["ImportPagePatch"];

/** Saves the metadata of a page, then marks it reviewed when asked (H-39: a change unmarks it). */
export function useSavePage(importId: string) {
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: async (save: {
      index: number;
      etag: string;
      patch: PagePatch | null;
      review: boolean;
    }) => {
      const path = { import_id: importId, index: save.index };
      if (save.patch !== null) {
        const { error, response } = await api.PATCH("/api/v1/imports/{import_id}/pages/{index}", {
          params: { path, header: { "If-Match": save.etag } },
          body: save.patch,
        });
        if (!response.ok) throw refusal(response, error);
      }
      if (save.review) {
        const { error, response } = await api.POST(
          "/api/v1/imports/{import_id}/pages/{index}:review",
          { params: { path } },
        );
        if (!response.ok) throw refusal(response, error);
      }
    },
    // On a refusal too: a 412 means the page changed, the form must start again from the server.
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["import-pages", activeOrganizationId, importId] }),
  });
}

export function useAcceptImport(importId: string) {
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: async ({ key, unsourced }: { key: string; unsourced: boolean }) => {
      const { data, error, response } = await api.POST("/api/v1/imports/{import_id}/accept", {
        params: {
          path: { import_id: importId },
          header: { [IDEMPOTENCY_HEADER]: key },
        },
        body: { unsourced_accepted: unsourced },
      });
      if (data === undefined) throw refusal(response, error);
      return data;
    },
    // 202: the pages are archived afterwards; the record now says `accepting` and is polled.
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["import", activeOrganizationId, importId] }),
  });
}

export function useRejectImport(importId: string) {
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/v1/imports/{import_id}/reject", {
        params: { path: { import_id: importId }, header: { [IDEMPOTENCY_HEADER]: key } },
      });
      if (data === undefined) throw refusal(response, error);
      return data;
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["import", activeOrganizationId, importId] }),
  });
}

/** Creates an import from a verified file (POST /imports, 202); one key per click. */
export function useCreateImport() {
  const { api } = useSession();
  return useMutation({
    retry: false,
    mutationFn: async (request: {
      key: string;
      fileId: string;
      target: { documentId: string } | { title: string; description: string | null };
    }) => {
      const body =
        "documentId" in request.target
          ? { file_id: request.fileId, document_id: request.target.documentId }
          : {
              file_id: request.fileId,
              document: {
                title: request.target.title,
                description: request.target.description,
              },
            };
      const { data, error, response } = await api.POST("/api/v1/imports", {
        params: { header: { [IDEMPOTENCY_HEADER]: request.key } },
        body,
      });
      if (data === undefined) throw refusal(response, error);
      return data;
    },
  });
}

export const KNOWN_REQUEST_ERRORS = [
  "FILE_NOT_CLEAN",
  "UNKNOWN_FILE",
  "VALIDATION_ERROR",
  "DOCUMENT_SEALED",
  "IMPORT_IN_PROGRESS",
  "IMPORT_NOT_REVIEWABLE",
  "IMPORT_PAGES_NOT_REVIEWED",
  "CONSENT_REQUIRED",
  "SACRED_NOT_ALLOWED",
  "VERSION_CONFLICT",
  "FORBIDDEN_ACTION",
  "MFA_REQUIRED",
];

/** i18n key of the message for a refused import request. */
export function importRequestErrorKey(error: unknown): string {
  if (!(error instanceof ApiError)) return "imports.requestErrors.generic";
  if (error.code !== null && KNOWN_REQUEST_ERRORS.includes(error.code)) {
    return `imports.requestErrors.${error.code}`;
  }
  // 404 and a malformed identifier (422 on the path) are the same answer (INV-5).
  if (error.status === 404 || error.status === 422) return "imports.requestErrors.NOT_FOUND";
  return "imports.requestErrors.generic";
}
