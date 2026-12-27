// Instance of the generated private API client (ARCHITECTURE.md §16.2): adds the access token
// and the active organization to each request, and reports the answers that ask the user to
// sign in again (401) or to present a second factor (403 MFA_REQUIRED, SEC-01). Every POST
// carries an `Idempotency-Key` (E2.5b): the one the call sets for its intent, else a new one.
import { createPrivateApiClient, type PrivateApiClient } from "@kimoko/api-private";

import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "./idempotency";

export const ORGANIZATION_HEADER = "X-Organization-Id";

export interface ApiClientHooks {
  /** Token of the request; given the one the API `refused`, a newer one if there is any. */
  accessToken(refused?: string): string | null | Promise<string | null>;
  /** Active organization sent as `X-Organization-Id`, unless the call sets it itself. */
  organizationId(): string | null;
  onUnauthenticated(): void;
  onSecondFactorRequired(): void;
}

/** Unsuccessful answer of the API, kept by TanStack Query as the query error. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    /** Business `code` of the problem, when the body carries one. */
    readonly code: string | null = null,
  ) {
    super(`API answered ${status}`);
  }
}

/** `code` of a parsed problem body (openapi-fetch's `error`), if any. */
export function codeOf(body: unknown): string | null {
  if (typeof body === "object" && body !== null && "code" in body) {
    return typeof body.code === "string" ? body.code : null;
  }
  return null;
}

/** Retry once a network failure or a 5xx; a 4xx answer does not change by retrying. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status < 500) return false;
  return failureCount < 1;
}

/** Business `code` of an `application/problem+json` answer (API_SPECIFICATION.md §3.1). */
export async function problemCode(response: Response): Promise<string | null> {
  if (!response.headers.get("content-type")?.includes("json")) return null;
  try {
    return codeOf(await response.clone().json());
  } catch {
    // Unreadable body: no code.
    return null;
  }
}

export function createApiClient(hooks: ApiClientHooks, baseUrl: string): PrivateApiClient {
  const client = createPrivateApiClient({
    baseUrl,
    async fetch(request) {
      // Sending consumes the body: the copy serves the second and last try. A 401 is answered
      // before the action runs, so a write goes again as it was, with its Idempotency-Key.
      const again = request.clone();
      const response = await globalThis.fetch(request);
      const refused = request.headers.get("Authorization")?.replace(/^Bearer /, "");
      if (response.status !== 401 || refused === undefined) return response;
      const token = await hooks.accessToken(refused);
      if (token === null || token === refused) return response;
      again.headers.set("Authorization", `Bearer ${token}`);
      return globalThis.fetch(again);
    },
  });
  client.use({
    async onRequest({ request }) {
      // Before any wait: a renewal may be slow, and the user may switch organization meanwhile.
      const organization = hooks.organizationId();
      const token = await hooks.accessToken();
      if (token) request.headers.set("Authorization", `Bearer ${token}`);
      if (organization && !request.headers.has(ORGANIZATION_HEADER)) {
        request.headers.set(ORGANIZATION_HEADER, organization);
      }
      if (request.method === "POST" && !request.headers.has(IDEMPOTENCY_HEADER)) {
        request.headers.set(IDEMPOTENCY_HEADER, newIdempotencyKey());
      }
      return request;
    },
    async onResponse({ response }) {
      if (response.status === 401) {
        hooks.onUnauthenticated();
      } else if (response.status === 403 && (await problemCode(response)) === "MFA_REQUIRED") {
        hooks.onSecondFactorRequired();
      }
      return response;
    },
  });
  return client;
}
