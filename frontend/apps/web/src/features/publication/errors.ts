// Messages of a failed action on a publication request (spec E10.5a §F, E10.5b §5). Never the
// server's text.
import { ApiError, codeOf } from "../../api/client";
import { firstFieldError } from "../documents/errors";

/** Why a doubt cannot be lifted (`409 CHECK_NOT_OVERRIDABLE`, `reason` at the root of the body). */
export const OVERRIDE_REASONS = [
  "not_uncertain",
  "not_blocking",
  "already_lifted",
  "not_latest_run",
];

/**
 * A refused action, with what the problem names: a field (422), pages (SCOPE_NOT_ARCHIVED) or
 * why a doubt cannot be lifted (one of `OVERRIDE_REASONS`, any other is dropped).
 */
export class PublicationError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly field: string | null = null,
    readonly fieldCode: string | null = null,
    readonly pageIds: string[] = [],
    readonly reason: string | null = null,
  ) {
    super(status, code);
  }
}

export function refusal(status: number, body: unknown): PublicationError {
  const { field, code } = firstFieldError(body);
  const read = typeof body === "object" && body !== null ? body : {};
  const ids =
    "page_ids" in read && Array.isArray(read.page_ids)
      ? read.page_ids.filter((id): id is string => typeof id === "string")
      : [];
  const reason =
    "reason" in read && typeof read.reason === "string" && OVERRIDE_REASONS.includes(read.reason)
      ? read.reason
      : null;
  return new PublicationError(status, codeOf(body), field, code, ids, reason);
}

/** Field errors the screen places next to their field. */
export const FIELD_ERRORS: Record<string, string[]> = {
  public_title: ["REQUIRED", "TOO_LONG"],
  public_description: ["TOO_LONG"],
  license: ["TOO_LONG"],
  expires_at: ["NOT_IN_THE_FUTURE"],
  scope: ["EMPTY"],
};

/** The field a refusal is about, with its message key; null when it names none we show. */
export function fieldError(error: unknown): { field: string; key: string } | null {
  if (!(error instanceof PublicationError)) return null;
  if (error.code === "RIGHTS_REQUIRED") {
    return { field: "license", key: "publication.options.licenseRequired" };
  }
  const { field, fieldCode } = error;
  if (field !== null && fieldCode !== null && FIELD_ERRORS[field]?.includes(fieldCode)) {
    return { field, key: `publication.errors.field.${field}.${fieldCode}` };
  }
  return null;
}

/**
 * i18n key of the message of a failed action; null when the global banner says it (MFA). A lost
 * answer or a 5xx: `error.action` (try again); another refusal: its own message.
 */
export function publicationErrorKey(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.status >= 500) return "publication.error.action";
  const field = fieldError(error);
  if (field !== null) return field.key;
  switch (error.code) {
    case "MFA_REQUIRED":
      return null;
    case "PUBLICATION_INVALID_TRANSITION":
      return "publication.error.transition";
    case "VERSION_CONFLICT":
      return "publication.error.conflict";
    case "DECLARATION_REQUIRED":
      return "publication.declaration.changed";
    case "SCOPE_NOT_ARCHIVED":
      return "publication.error.scopeNotArchived";
    case "SACRED_NOT_PUBLISHABLE":
      return "publication.error.sacred";
  }
  if (error.status === 404) return "publication.error.notFound";
  if (error.status === 403) return "publication.error.forbidden";
  // Any other refusal (428, a code not known here): not a connection matter.
  return "publication.error.unexpected";
}

/** What a failed recheck says (spec §5): null when the second-factor banner says it. */
export function recheckErrorKey(error: unknown): {
  key: string | null;
  retry: boolean;
  reread: boolean;
} {
  if (!(error instanceof ApiError) || error.status >= 500) {
    return { key: "publication.error.recheck", retry: true, reread: false };
  }
  if (error.code === "MFA_REQUIRED") return { key: null, retry: false, reread: false };
  if (error.code === "PUBLICATION_INVALID_TRANSITION") {
    return { key: "publication.error.transition", retry: false, reread: true };
  }
  if (error.status === 404 || error.status === 422) {
    return { key: "publication.error.notFound", retry: false, reread: true };
  }
  if (error.status === 403) {
    return { key: "publication.checks.recheckRestricted", retry: false, reread: false };
  }
  return { key: "publication.error.unexpected", retry: false, reread: false };
}

/**
 * Where and what a refused lifting says (spec §5): under the reason ("field"), in the dialog,
 * in the section once the dialog is closed (the results are read again), or by the banner.
 */
export function overrideErrorKey(error: unknown): {
  where: "field" | "dialog" | "section" | "mfa";
  key: string | null;
  retry: boolean;
} {
  const base = "publication.checks.override.errors";
  if (!(error instanceof ApiError) || error.status >= 500) {
    return { where: "dialog", key: "publication.error.action", retry: true };
  }
  if (error.code === "MFA_REQUIRED") return { where: "mfa", key: null, retry: false };
  const pub = error instanceof PublicationError ? error : null;
  if (error.status === 422 && pub?.field === "reason" && pub.fieldCode === "LENGTH") {
    return { where: "field", key: `${base}.length`, retry: false };
  }
  if (error.code === "CHECK_NOT_OVERRIDABLE") {
    const reason = pub?.reason ?? null;
    return { where: "section", key: `${base}.${reason ?? "generic"}`, retry: false };
  }
  if (error.code === "PUBLICATION_INVALID_TRANSITION") {
    return { where: "section", key: "publication.error.transition", retry: false };
  }
  if (error.status === 404) return { where: "section", key: `${base}.notFound`, retry: false };
  if (error.status === 403) {
    return { where: "dialog", key: "publication.checks.override.forbidden", retry: false };
  }
  return { where: "dialog", key: "publication.error.unexpected", retry: false };
}
