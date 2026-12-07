import { ApiError } from "../../api/client";

const KNOWN_ERRORS = [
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
