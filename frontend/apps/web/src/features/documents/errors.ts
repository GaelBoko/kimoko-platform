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
  if (code !== null && KNOWN_ERRORS.includes(code)) return `documents.errors.${code}`;
  return "documents.errors.generic";
}

/** Same, for a read by identifier: a malformed one (422) is not found, like any other (INV-5). */
export function readErrorKey(error: unknown): string | null {
  if (error instanceof ApiError && error.status === 422) return "documents.errors.NOT_FOUND";
  return documentErrorKey(error);
}
