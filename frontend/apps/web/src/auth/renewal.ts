// Why the identity service did not give a token, and how long to wait before the next try.
import { ErrorResponse, ErrorTimeout } from "oidc-client-ts";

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

// The library only has these messages for an HTTP 5xx or the page of a proxy.
const NOT_THE_SERVICE = /\(5\d\d\)|^Invalid response Content-Type/;

/** True when the exchange of the code failed because the identity service could not answer. */
export function isOutage(error: unknown): boolean {
  if (error instanceof ErrorResponse) return !isRefusal(error);
  if (error instanceof TypeError || error instanceof ErrorTimeout) return true;
  return error instanceof Error && NOT_THE_SERVICE.test(error.message);
}
