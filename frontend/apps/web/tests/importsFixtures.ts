// Fictitious imports served by the fake API of the import screens (E7.4).
import { DOC, documentsApi } from "./documentsFixtures";
import { type Api, json } from "./support";

export const IMPORT = "0193a000-0000-7000-8000-0000000000e1";
export const FILE = "0193a000-0000-7000-8000-0000000000f1";

export function importRecord(state: string, patch: Record<string, unknown> = {}) {
  return {
    id: IMPORT,
    document_id: DOC,
    state,
    original_format: "docx",
    page_count: state === "converting" ? null : 3,
    archived_pages: 0,
    error_code: null,
    conversion_engine: "libreoffice",
    rendition_file_id: null,
    unsourced_accepted: false,
    created_at: "2026-12-18T09:00:00Z",
    ...patch,
  };
}

export function importPage(index: number, patch: Record<string, unknown> = {}) {
  return {
    index,
    title: `Mouyondzi — page ${index}`,
    title_is_default: true,
    date_start: null,
    date_end: null,
    date_precision: "undated",
    sensitivity: "none",
    author_id: "0193a000-0000-7000-8000-0000000000ff",
    reviewed: false,
    rendition_file_id: `0193a000-0000-7000-8000-00000000a0${index}`,
    preview_file_id: `0193a000-0000-7000-8000-00000000b0${index}`,
    created_page_id: null,
    etag: `"p${index}-v1"`,
    ...patch,
  };
}

export const problem = (status: number, code: string, extra: Record<string, unknown> = {}) =>
  json({ status, code, ...extra }, status);

/** The import endpoints; `answer` takes over first (a `null` falls back to these). */
export function importsApi(answer: (request: Request, path: string) => Response | null): Api {
  return documentsApi((request) => {
    const path = new URL(request.url).pathname;
    const custom = answer(request, path);
    if (custom !== null) return custom;
    if (path.endsWith("/download-url")) {
      return json({ url: "/api/v1/files/content/miniature", expires_at: "2026-12-18T09:01:00Z" });
    }
    return null;
  });
}
