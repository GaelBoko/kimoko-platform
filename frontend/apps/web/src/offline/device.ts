// What concerns the whole device, whoever is signed in (SEC-17).
import { db, only, removeDocuments, type Scope } from "./database";

const KEPT_MS = 7 * 24 * 60 * 60 * 1000;
const LAST = "last";

export interface UnsentCount {
  total: number;
  /** Those entered by someone else than the person asking. */
  others: number;
}

/** Documents with something left to send, all persons and organizations together. */
export async function countUnsent(userId: string): Promise<UnsentCount> {
  // Read from the index alone: no content is loaded.
  const keys = await db.operations.orderBy("[userId+documentId]").uniqueKeys();
  const owners = (keys as unknown as [string, string][]).map(([owner]) => owner);
  return { total: owners.length, others: owners.filter((owner) => owner !== userId).length };
}

/** Synced documents stay seven days at most. */
export function purge(now: number): Promise<void> {
  return db.transaction("rw", db.tables, async () => {
    const old = db.documents.where("syncedAt").belowOrEqual(now - KEPT_MS);
    await removeDocuments(await old.primaryKeys());
  });
}

/** The next use, in this tab or another, starts from an empty database. */
export const erase = (): Promise<void> => db.delete({ disableAutoOpen: false });

export async function remember(person: Scope): Promise<void> {
  await db.device.put(only(person), LAST);
}
export const last = (): Promise<Scope | undefined> => db.device.get(LAST);
export const forget = (): Promise<void> => db.device.delete(LAST);
