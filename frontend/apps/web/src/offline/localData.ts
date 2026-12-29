// Way into the local database for the code that is always loaded: Dexie comes with the first
// call, and a browser without IndexedDB, or refusing it, never breaks the application.
import type { Scope } from "./database";
import type { UnsentCount } from "./device";

async function attempt<T>(
  work: (device: typeof import("./device")) => Promise<T>,
  /** Without IndexedDB, nothing was ever stored. */
  missing: T,
  failed: T,
): Promise<T> {
  try {
    if ((globalThis.indexedDB as IDBFactory | undefined) === undefined) return missing;
    return await work(await import("./device"));
  } catch {
    return failed;
  }
}

/** Unsent drafts of the whole device, to warn before a sign-out; `null`: could not be read. */
export const countUnsentDrafts = (userId: string) =>
  attempt<UnsentCount | null>(
    (device) => device.countUnsent(userId),
    { total: 0, others: 0 },
    null,
  );

/** Erases everything, unsent drafts included. `false`: data may remain on the device. */
export const eraseLocalData = () =>
  attempt((device) => device.erase().then(() => true), true, false);

export const purgeSynced = (now = Date.now()) =>
  attempt((device) => device.purge(now), undefined, undefined);

/** Last person signed in on this device: two identifiers, never a token. */
export const rememberPerson = (person: Scope) =>
  attempt((device) => device.remember(person), undefined, undefined);

export const lastPerson = () =>
  attempt<Scope | null>(async (device) => (await device.last()) ?? null, null, null);

export const forgetPerson = () => attempt((device) => device.forget(), undefined, undefined);
