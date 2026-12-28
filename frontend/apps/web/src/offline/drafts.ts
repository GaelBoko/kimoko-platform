// Collects made offline: new documents only. A draft and its `create_*` operation are written
// in one transaction; correcting a draft not sent yet rewrites or removes that operation.
import { newUuidV7 } from "../uuid";
import {
  type BlockPayload,
  db,
  type DocumentPayload,
  type DraftBlock,
  type DraftDocument,
  type DraftFile,
  type DraftOperation,
  type DraftPage,
  only,
  type PagePayload,
  removeDocuments,
  type Scope,
} from "./database";

/** Largest batch the API accepts (API_SPECIFICATION.md §9.11). */
export const BATCH_SIZE = 200;

export interface CapturedFile {
  blob: Blob;
  name: string;
}

/** Already sent, deleted, or someone else's: the difference is not told. */
export class DraftUnavailableError extends Error {
  override name = "DraftUnavailableError";
}

const write = <T>(work: () => Promise<T>) => db.transaction("rw", db.tables, work);

const owns = (scope: Scope) => (row: Scope) =>
  row.userId === scope.userId && row.organizationId === scope.organizationId;

function check<T extends Scope>(scope: Scope, row: T | undefined): T {
  if (row === undefined || !owns(scope)(row)) throw new DraftUnavailableError();
  return row;
}

async function openDocument(scope: Scope, id: string): Promise<void> {
  const document = check(scope, await db.documents.get(id));
  if (document.syncedAt !== null) throw new DraftUnavailableError();
}

const enqueue = (scope: Scope, documentId: string, operation: DraftOperation) =>
  db.operations.add({ ...only(scope), documentId, operation });

/** The operation of a draft that can still be corrected. */
async function pending(scope: Scope, clientId: string, type: DraftOperation["type"]) {
  const queued = await db.operations.where("operation.client_id").equals(clientId).first();
  const row = check(scope, queued);
  if (row.operation.type !== type) throw new DraftUnavailableError();
  return row;
}

async function rewrite(
  scope: Scope,
  id: string,
  { type, payload }: Pick<DraftOperation, "type" | "payload">,
) {
  const row = await pending(scope, id, type);
  // A new `op_id`: if the previous one was being sent, its answer must not cover this content.
  const operation = { ...row.operation, op_id: newUuidV7(), payload } as DraftOperation;
  await db.operations.put({ ...row, operation });
  return row;
}

const putFile = (scope: Scope, documentId: string, blockId: string, { blob, name }: CapturedFile) =>
  db.files.put({
    ...only(scope),
    blockId,
    documentId,
    name,
    type: blob.type,
    size: blob.size,
    blob,
  });

/** A document with nothing left to send is synced: read-only here, then purged (SEC-17). */
async function settle(documentId: string, now = Date.now()): Promise<void> {
  const left = await db.operations.where("documentId").equals(documentId).count();
  if (left === 0) await db.documents.update(documentId, { syncedAt: now });
}

async function removeBlocks(ids: string[]): Promise<void> {
  await db.operations.where("operation.client_id").anyOf(ids).delete();
  await db.files.bulkDelete(ids);
  await db.blocks.bulkDelete(ids);
}

export function createDocument(scope: Scope, payload: DocumentPayload): Promise<string> {
  const id = newUuidV7();
  return write(async () => {
    const seq = await enqueue(scope, id, {
      op_id: newUuidV7(),
      type: "create_document",
      client_id: id,
      payload,
    });
    return db.documents.add({ ...only(scope), id, seq, payload, syncedAt: null });
  });
}

export function updateDocument(scope: Scope, id: string, payload: DocumentPayload): Promise<void> {
  return write(async () => {
    await rewrite(scope, id, { type: "create_document", payload });
    await db.documents.update(id, { payload });
  });
}

export function deleteDocument(scope: Scope, id: string): Promise<void> {
  return write(async () => {
    await pending(scope, id, "create_document");
    await removeDocuments([id]);
  });
}

export function createPage(
  scope: Scope,
  documentId: string,
  payload: PagePayload,
): Promise<string> {
  const id = newUuidV7();
  return write(async () => {
    await openDocument(scope, documentId);
    const seq = await enqueue(scope, documentId, {
      op_id: newUuidV7(),
      type: "create_page",
      client_id: id,
      document_id: documentId,
      payload,
    });
    return db.pages.add({ ...only(scope), id, seq, documentId, payload });
  });
}

export function updatePage(scope: Scope, id: string, payload: PagePayload): Promise<void> {
  return write(async () => {
    await rewrite(scope, id, { type: "create_page", payload });
    await db.pages.update(id, { payload });
  });
}

export function deletePage(scope: Scope, id: string): Promise<void> {
  return write(async () => {
    const { seq, documentId } = await pending(scope, id, "create_page");
    await removeBlocks(await db.blocks.where("pageId").equals(id).primaryKeys());
    await db.operations.delete(seq);
    await db.pages.delete(id);
    await settle(documentId);
  });
}

export function createBlock(
  scope: Scope,
  pageId: string,
  payload: BlockPayload,
  file?: CapturedFile,
): Promise<string> {
  const id = newUuidV7();
  return write(async () => {
    const { documentId } = check(scope, await db.pages.get(pageId));
    await openDocument(scope, documentId);
    const seq = await enqueue(scope, documentId, {
      op_id: newUuidV7(),
      type: "create_block",
      client_id: id,
      page_id: pageId,
      payload,
    });
    if (file !== undefined) await putFile(scope, documentId, id, file);
    return db.blocks.add({ ...only(scope), id, seq, documentId, pageId, payload });
  });
}

/** Keeps the captured file unless another one is given. */
export function updateBlock(
  scope: Scope,
  id: string,
  payload: BlockPayload,
  file?: CapturedFile,
): Promise<void> {
  return write(async () => {
    const { documentId } = await rewrite(scope, id, { type: "create_block", payload });
    await db.blocks.update(id, { payload });
    if (file !== undefined) await putFile(scope, documentId, id, file);
  });
}

export function deleteBlock(scope: Scope, id: string): Promise<void> {
  return write(async () => {
    const { documentId } = await pending(scope, id, "create_block");
    await removeBlocks([id]);
    await settle(documentId);
  });
}

const scoped = (scope: Scope): [string, string] => [scope.userId, scope.organizationId];

export const listDocuments = (scope: Scope): Promise<DraftDocument[]> =>
  db.documents.where("[userId+organizationId]").equals(scoped(scope)).sortBy("seq");

export const listPages = (scope: Scope, documentId: string): Promise<DraftPage[]> =>
  db.pages.where("documentId").equals(documentId).filter(owns(scope)).sortBy("seq");

export const listBlocks = (scope: Scope, pageId: string): Promise<DraftBlock[]> =>
  db.blocks.where("pageId").equals(pageId).filter(owns(scope)).sortBy("seq");

export async function getDocument(scope: Scope, id: string): Promise<DraftDocument | undefined> {
  const document = await db.documents.get(id);
  return document !== undefined && owns(scope)(document) ? document : undefined;
}

export async function getFile(scope: Scope, blockId: string): Promise<DraftFile | undefined> {
  const file = await db.files.get(blockId);
  return file !== undefined && owns(scope)(file) ? file : undefined;
}

/** The oldest operations to send, in order (the index keeps the order of `seq`). */
export async function nextBatch(scope: Scope): Promise<DraftOperation[]> {
  const rows = await db.operations
    .where("[userId+organizationId]")
    .equals(scoped(scope))
    .limit(BATCH_SIZE)
    .toArray();
  return rows.map((row) => row.operation);
}

/** Records what the server applied. */
export function markApplied(scope: Scope, opIds: string[], now = Date.now()): Promise<void> {
  return write(async () => {
    const found = await db.operations.where("operation.op_id").anyOf(opIds).toArray();
    const applied = found.filter(owns(scope));
    await db.operations.bulkDelete(applied.map((row) => row.seq));
    for (const documentId of new Set(applied.map((row) => row.documentId))) {
      await settle(documentId, now);
    }
  });
}
