// Messages of a refused change of a check rule (spec E10.5c §4). Never the server's text.
import { ApiError, codeOf } from "../../api/client";
import { firstFieldError } from "../documents/errors";
import { EDITABLE_PARAMETERS } from "./policies";

/** A refused PUT, with the field a 422 names (`parameters.<key>`). */
export class PolicyError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly field: string | null = null,
    readonly fieldCode: string | null = null,
  ) {
    super(status, code);
  }
}

export function policyRefusal(status: number, body: unknown): PolicyError {
  const { field, code } = firstFieldError(body);
  return new PolicyError(status, codeOf(body), field, code);
}

export interface PolicyErrorKey {
  /** null: the second-factor banner says it. */
  key: string | null;
  where: "field" | "form" | "screen";
  retry: boolean;
  /** The list is read again. */
  reread: boolean;
  /** The parameter the message goes under (`where: "field"`). */
  field?: string;
}

const PREFIX = "parameters.";

/** Where and what a refused change says; `code` is the rule being changed. */
export function policyErrorKey(error: unknown, code = ""): PolicyErrorKey {
  const base = "policies.errors";
  if (!(error instanceof ApiError) || error.status >= 500) {
    return { key: `${base}.save`, where: "form", retry: true, reread: false };
  }
  if (error.code === "MFA_REQUIRED") {
    return { key: null, where: "form", retry: false, reread: false };
  }
  if (error.status === 403) {
    return { key: `${base}.forbidden`, where: "form", retry: false, reread: false };
  }
  if (error.status === 404) {
    return { key: `${base}.notFound`, where: "screen", retry: false, reread: true };
  }
  if (error.code === "POLICY_NOT_WEAKENABLE") {
    return { key: `${base}.notWeakenable`, where: "form", retry: false, reread: true };
  }
  if (error.code === "VERSION_CONFLICT") {
    return { key: `${base}.conflict`, where: "form", retry: false, reread: true };
  }
  if (error.status === 422) {
    const failed = error instanceof PolicyError ? error : null;
    const key = failed?.field?.startsWith(PREFIX) ? failed.field.slice(PREFIX.length) : null;
    if (
      failed?.fieldCode === "OUT_OF_RANGE" &&
      key !== null &&
      (EDITABLE_PARAMETERS[code] ?? []).includes(key)
    ) {
      return { key: `${base}.range`, where: "field", retry: false, reread: false, field: key };
    }
    return { key: `${base}.unknownParameter`, where: "form", retry: false, reread: false };
  }
  return { key: `${base}.unexpected`, where: "form", retry: false, reread: false };
}

/** i18n key of a failed read; null when the second-factor banner says it. */
export function policiesReadErrorKey(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.status >= 500) return "policies.errors.load";
  if (error.code === "MFA_REQUIRED") return null;
  if (error.status === 403) return "policies.errors.forbidden";
  return "policies.errors.loadNotFound";
}
