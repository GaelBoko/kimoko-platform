import { ApiError } from "../../api/client";

const KNOWN_ERRORS = [
  "ALREADY_LINKED",
  "DOCUMENT_SEALED",
  "FILE_NOT_CLEAN",
  "FILE_TOO_LARGE",
  "FORBIDDEN_ACTION",
  "NOT_FOUND",
  "PAGE_SEALED",
  "PAYLOAD_TOO_LARGE",
  "REORDER_SET_MISMATCH",
  "SLUG_FROZEN",
  "SLUG_TAKEN",
  "TOO_MANY",
  "UNKNOWN_SOURCE",
  "UNSUPPORTED_MEDIA_TYPE",
  "UPLOAD_EXPIRED",
  "VALIDATION_ERROR",
  "VERSION_CONFLICT",
];

/** i18n key of the message for a failed request on documents; null when the banner says it. */
export function documentErrorKey(error: unknown): string | null {
  const code = error instanceof ApiError ? error.code : null;
  if (code === "MFA_REQUIRED") return null;
  if (error instanceof PatchError && error.field === "continues_document_id") {
    if (error.fieldCode === "CYCLE") return "documents.errors.CONTINUES_CYCLE";
    if (error.fieldCode === "INVALID") return "documents.errors.CONTINUES_INVALID";
  }
  if (code !== null && KNOWN_ERRORS.includes(code)) return `documents.errors.${code}`;
  return "documents.errors.generic";
}

/** Failed modification of a document: keeps the field a 422 names (E8.4, `errors[0]`). */
export class PatchError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly field: string | null,
    readonly fieldCode: string | null,
  ) {
    super(status, code);
  }
}

/** First `{field, code}` of a problem body, if any. */
export function firstFieldError(body: unknown): { field: string | null; code: string | null } {
  if (typeof body !== "object" || body === null || !("errors" in body)) {
    return { field: null, code: null };
  }
  const first: unknown = Array.isArray(body.errors) ? body.errors[0] : undefined;
  if (typeof first !== "object" || first === null) return { field: null, code: null };
  const field = "field" in first && typeof first.field === "string" ? first.field : null;
  const code = "code" in first && typeof first.code === "string" ? first.code : null;
  return { field, code };
}

/** Same, for a read by identifier: a malformed one (422) is not found, like any other (INV-5). */
export function readErrorKey(error: unknown): string | null {
  if (error instanceof ApiError && error.status === 422) return "documents.errors.NOT_FOUND";
  return documentErrorKey(error);
}

/** Failed read of the timeline; keeps whether a 422 names a field (API_SPECIFICATION.md §3.1). */
export class TimelineError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly hasFields: boolean,
  ) {
    super(status, code);
  }
}

/** Fields named by a problem body (`errors`), if any. */
export function hasFieldErrors(body: unknown): boolean {
  if (typeof body !== "object" || body === null || !("errors" in body)) return false;
  return Array.isArray(body.errors) && body.errors.length > 0;
}

/**
 * Message of a failed read of the timeline; null when the banner says it. A 422 that names a
 * field is the period (`from` after `to`); any other 422, like a 404, is a document not found.
 */
export function timelineErrorKey(error: unknown, next: boolean): string | null {
  if (error instanceof TimelineError && error.status === 422 && error.hasFields) {
    return "timeline.errors.VALIDATION_ERROR";
  }
  if (error instanceof ApiError && (error.status === 422 || error.status === 404)) {
    return "documents.errors.NOT_FOUND";
  }
  if (error instanceof ApiError && error.code === "MFA_REQUIRED") return null;
  return next ? "timeline.moreFailed" : "timeline.loadFailed";
}
