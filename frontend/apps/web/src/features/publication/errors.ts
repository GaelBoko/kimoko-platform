// Messages of a failed action on a publication request (spec E10.5a §F). Never the server's text.
import { ApiError, codeOf } from "../../api/client";
import { firstFieldError } from "../documents/errors";

/** A refused action, with what the problem names: a field (422) or pages (SCOPE_NOT_ARCHIVED). */
export class PublicationError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly field: string | null = null,
    readonly fieldCode: string | null = null,
    readonly pageIds: string[] = [],
  ) {
    super(status, code);
  }
}

export function refusal(status: number, body: unknown): PublicationError {
  const { field, code } = firstFieldError(body);
  const ids =
    typeof body === "object" && body !== null && "page_ids" in body && Array.isArray(body.page_ids)
      ? body.page_ids.filter((id): id is string => typeof id === "string")
      : [];
  return new PublicationError(status, codeOf(body), field, code, ids);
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
