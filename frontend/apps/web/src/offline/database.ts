// Local database of the collects made offline (SEC-17): the drafts and captured files of this
// device's users, never a token, another person's page or an archive original.
// Imports Dexie: reached only through a dynamic import (see localData.ts).
import type { components } from "@kimoko/api-private";
import { Dexie, type Table } from "dexie";

type Schemas = components["schemas"];
export type DocumentPayload = Schemas["NewDocumentIn"];
export type PagePayload = Omit<Schemas["PageIn"], "blocks">;
/** Without `file_id`: the captured file, if any, is in `files` until it is uploaded (E14.3). */
export type BlockPayload = Omit<Schemas["BlockIn"], "file_id">;

/** Whose data: every read and write of the drafts takes one. */
export interface Scope {
  userId: string;
  organizationId: string;
}

/** Operation of a batch (API_SPECIFICATION.md §9.11); no irreversible type (DOM-15). */
export type DraftOperation = { op_id: string; client_id: string } & (
  | { type: "create_document"; payload: DocumentPayload }
  | { type: "create_page"; document_id: string; payload: PagePayload }
  | { type: "create_block"; page_id: string; payload: BlockPayload }
);

/** `seq`, given by the operation queue, is also the order of display. */
interface Draft extends Scope {
  id: string;
  seq: number;
}
export interface DraftDocument extends Draft {
  payload: DocumentPayload;
  /** When its last operation was applied by the server; `null` until then. */
  syncedAt: number | null;
}
export interface DraftPage extends Draft {
  documentId: string;
  payload: PagePayload;
}
export interface DraftBlock extends Draft {
  documentId: string;
  pageId: string;
  payload: BlockPayload;
}
export interface DraftFile extends Scope {
  blockId: string;
  documentId: string;
  name: string;
  type: string;
  size: number;
  blob: Blob;
}
export interface QueuedOperation extends Scope {
  seq: number;
  documentId: string;
  operation: DraftOperation;
}

class OfflineDatabase extends Dexie {
  declare documents: Table<DraftDocument, string>;
  declare pages: Table<DraftPage, string>;
  declare blocks: Table<DraftBlock, string>;
  declare files: Table<DraftFile, string>;
  declare operations: Table<QueuedOperation, number, Omit<QueuedOperation, "seq">>;
  declare device: Table<Scope, string>;

  constructor() {
    super("kimoko");
    this.version(1).stores({
      documents: "id, [userId+organizationId], syncedAt",
      pages: "id, documentId",
      blocks: "id, documentId, pageId",
      files: "blockId, documentId",
      operations:
        "++seq, [userId+organizationId], [userId+documentId], documentId, &operation.op_id, &operation.client_id",
      device: "",
    });
  }
}

export const db = new OfflineDatabase();

/** Only the two identifiers, whatever else the object carries. */
export const only = ({ userId, organizationId }: Scope): Scope => ({ userId, organizationId });

/** Deletes documents with everything they hold. To be called inside a transaction. */
export async function removeDocuments(ids: string[]): Promise<void> {
  for (const table of [db.pages, db.blocks, db.files, db.operations]) {
    await table.where("documentId").anyOf(ids).delete();
  }
  await db.documents.bulkDelete(ids);
}
