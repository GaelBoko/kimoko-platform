// Why a token renewal failed, and how long to wait before the next try.
import { ErrorResponse } from "oidc-client-ts";

export const FIRST_RETRY_MS = 5_000;
export const LONGEST_RETRY_MS = 60_000;

// OAuth-shaped errors of a service that is down: `unknown_error` is Keycloak's HTTP 500.
const OUTAGES = ["server_error", "temporarily_unavailable", "unknown_error"];

/**
 * True when the identity service refused the renewal. Anything else (failed fetch, timeout, HTTP
 * status without an OAuth error, page of a proxy) says nothing about the session.
 */
export function isRefusal(error: unknown): boolean {
  return error instanceof ErrorResponse && !OUTAGES.includes(error.error ?? "");
}
