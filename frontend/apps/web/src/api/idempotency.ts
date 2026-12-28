// `Idempotency-Key` of the action POSTs (API_SPECIFICATION.md §5.1, E2.5b): the PWA sends a
// UUIDv7. A key names one *intent* of the user, not one HTTP request: every new attempt of the
// same action (TanStack Query retry, the user clicking again after a lost answer) sends the same
// key, so the API answers the first response instead of running the action twice.
import { useCallback, useState } from "react";

import { newUuidV7 } from "../uuid";

export const IDEMPOTENCY_HEADER = "Idempotency-Key";

export const newIdempotencyKey = newUuidV7;

/**
 * Key of the current intent of a form or button. `renew` starts a new intent: after a success,
 * or when the request changes (another body under the same key would be `409`).
 */
export function useIdempotencyKey(): { key: string; renew: () => void } {
  const [key, setKey] = useState(() => newIdempotencyKey());
  const renew = useCallback(() => setKey(newIdempotencyKey()), []);
  return { key, renew };
}
