// `Idempotency-Key` of the action POSTs (API_SPECIFICATION.md §5.1, E2.5b): the PWA sends a
// UUIDv7. A key names one *intent* of the user, not one HTTP request: every new attempt of the
// same action (TanStack Query retry, the user clicking again after a lost answer) sends the same
// key, so the API answers the first response instead of running the action twice.
import { useCallback, useState } from "react";

export const IDEMPOTENCY_HEADER = "Idempotency-Key";

const hex = (bytes: Uint8Array) =>
  Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");

/** UUIDv7 (RFC 9562 §5.7): 48-bit Unix time in milliseconds, version 7, variant 10, random. */
export function newIdempotencyKey(now: number = Date.now()): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let time = now;
  for (let i = 5; i >= 0; i--) {
    bytes[i] = time % 256;
    time = Math.floor(time / 256);
  }
  bytes[6] = 0x70 | ((bytes[6] ?? 0) & 0x0f);
  bytes[8] = 0x80 | ((bytes[8] ?? 0) & 0x3f);
  const h = hex(bytes);
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/**
 * Key of the current intent of a form or button. `renew` starts a new intent: after a success,
 * or when the request changes (another body under the same key would be `409`).
 */
export function useIdempotencyKey(): { key: string; renew: () => void } {
  const [key, setKey] = useState(() => newIdempotencyKey());
  const renew = useCallback(() => setKey(newIdempotencyKey()), []);
  return { key, renew };
}
