// @vitest-environment node
// jsdom's Blob cannot be stored: structuredClone only knows the one of Node.
import "fake-indexeddb/auto";
import { afterEach, describe, expect, it, vi } from "vitest";

import { db } from "../src/offline/database";
import * as drafts from "../src/offline/drafts";
import * as local from "../src/offline/localData";

const DAY = 24 * 60 * 60 * 1000;
const me = { userId: "u1", organizationId: "o1" };
const others = [
  { userId: "u2", organizationId: "o1" },
  { userId: "u1", organizationId: "o2" },
];
const page = { title: "Le marché", unsourced_accepted: false };
const block = { type: "image", sensitivity: "none", sacred_archive_requested: false } as const;
const file = { blob: new Blob(["photo"], { type: "image/jpeg" }), name: "p.jpg" };
const refused = drafts.DraftUnavailableError;

async function collect(scope = me) {
  const documentId = await drafts.createDocument(scope, { title: "Collecte" });
  const pageId = await drafts.createPage(scope, documentId, page);
  const blockId = await drafts.createBlock(scope, pageId, block, file);
  return { documentId, pageId, blockId };
}
const sendAll = async (now?: number) =>
  drafts.markApplied(
    me,
    (await drafts.nextBatch(me)).map((operation) => operation.op_id),
    now,
  );
const counts = () =>
  Promise.all([db.documents, db.pages, db.blocks, db.files, db.operations].map((t) => t.count()));

afterEach(async () => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  expect(await local.eraseLocalData()).toBe(true);
});

describe("drafts of a person in an organization", () => {
  it("shows and changes nothing for anyone else, even by identifier", async () => {
    const { documentId, pageId, blockId } = await collect();
    const [first] = await drafts.nextBatch(me);
    for (const other of others) {
      expect(await drafts.listDocuments(other)).toEqual([]);
      expect(await drafts.getDocument(other, documentId)).toBeUndefined();
      expect(await drafts.listPages(other, documentId)).toEqual([]);
      expect(await drafts.listBlocks(other, pageId)).toEqual([]);
      expect(await drafts.getFile(other, blockId)).toBeUndefined();
      expect(await drafts.nextBatch(other)).toEqual([]);
      for (const attempt of [
        drafts.updateDocument(other, documentId, { title: "x" }),
        drafts.deleteDocument(other, documentId),
        drafts.createPage(other, documentId, page),
        drafts.updatePage(other, pageId, page),
        drafts.deletePage(other, pageId),
        drafts.createBlock(other, pageId, block),
        drafts.updateBlock(other, blockId, block),
        drafts.deleteBlock(other, blockId),
      ]) {
        await expect(attempt).rejects.toThrow(refused);
      }
      await drafts.markApplied(other, [first?.op_id ?? ""]);
    }
    expect(await counts()).toEqual([1, 1, 1, 1, 3]);
    expect((await drafts.getFile(me, blockId))?.size).toBe(5);
  });

  it("queues creations in order, by batches of 200", async () => {
    const documentId = await drafts.createDocument(me, { title: "Collecte" });
    const pages: string[] = [];
    for (let i = 0; i < 204; i++) pages.push(await drafts.createPage(me, documentId, page));
    const batch = await drafts.nextBatch(me);
    expect(batch.map((o) => o.client_id)).toEqual([documentId, ...pages.slice(0, 199)]);
    expect(batch[1]).toMatchObject({ type: "create_page", document_id: documentId, payload: page });
    expect(batch[1]?.op_id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-7/);

    await sendAll();
    expect((await drafts.nextBatch(me)).map((o) => o.client_id)).toEqual(pages.slice(199));
    expect((await drafts.getDocument(me, documentId))?.syncedAt).toBeNull();
    expect((await drafts.listPages(me, documentId)).map((p) => p.id)).toEqual(pages);
  });

  it("writes a draft and its operation together or not at all", async () => {
    const { documentId, pageId } = await collect();
    const fail = () => {
      throw new Error("device full");
    };
    // The operation comes first, the draft last: each one in turn fails.
    for (const table of [db.operations, db.blocks]) {
      table.hook("creating").subscribe(fail);
      await expect(drafts.createBlock(me, pageId, block, file)).rejects.toThrow("device full");
      table.hook("creating").unsubscribe(fail);
    }
    db.documents.hook("updating").subscribe(fail);
    await expect(drafts.updateDocument(me, documentId, { title: "x" })).rejects.toThrow();
    db.documents.hook("updating").unsubscribe(fail);
    expect(await counts()).toEqual([1, 1, 1, 1, 3]);
    expect((await drafts.nextBatch(me))[0]?.payload).toEqual({ title: "Collecte" });
  });

  it("corrects a draft by rewriting its operation, in its place", async () => {
    const { documentId, pageId, blockId } = await collect();
    const before = await drafts.nextBatch(me);
    await drafts.updateDocument(me, documentId, { title: "Corrigé" });
    await drafts.updatePage(me, pageId, { ...page, title: "Le port" });
    await drafts.updateBlock(me, blockId, { ...block, caption: "Quai" });
    const after = await drafts.nextBatch(me);
    expect(after.map((o) => o.client_id)).toEqual([documentId, pageId, blockId]);
    expect(after.map((o) => o.type)).toEqual(before.map((o) => o.type));
    expect(after.map((o) => o.payload)).toEqual([
      { title: "Corrigé" },
      { ...page, title: "Le port" },
      { ...block, caption: "Quai" },
    ]);
    expect((await drafts.listDocuments(me))[0]?.payload.title).toBe("Corrigé");
    expect((await drafts.getFile(me, blockId))?.name).toBe("p.jpg");
    // The answer to what was sent before the correction does not cover it.
    await drafts.markApplied(
      me,
      before.map((o) => o.op_id),
    );
    expect(await drafts.nextBatch(me)).toEqual(after);
    await expect(drafts.updateDocument(me, pageId, { title: "x" })).rejects.toThrow(refused);
  });

  it("removes what a deleted draft holds, with its operations", async () => {
    const { documentId, pageId, blockId } = await collect();
    await drafts.createBlock(me, pageId, block, file);
    await drafts.deleteBlock(me, blockId);
    expect(await counts()).toEqual([1, 1, 1, 1, 3]);
    await drafts.deletePage(me, pageId);
    expect(await counts()).toEqual([1, 0, 0, 0, 1]);
    await drafts.createBlock(me, await drafts.createPage(me, documentId, page), block, file);
    await drafts.deleteDocument(me, documentId);
    expect(await counts()).toEqual([0, 0, 0, 0, 0]);
  });

  it("no longer changes a synced document, and drops it after seven days", async () => {
    const { documentId, pageId, blockId } = await collect();
    await sendAll(10 * DAY);
    await collect();
    for (const attempt of [
      drafts.updateDocument(me, documentId, { title: "x" }),
      drafts.createPage(me, documentId, page),
      drafts.createBlock(me, pageId, block),
      drafts.deleteBlock(me, blockId),
    ]) {
      await expect(attempt).rejects.toThrow(refused);
    }
    await local.purgeSynced(17 * DAY - 1);
    expect(await counts()).toEqual([2, 2, 2, 2, 3]);
    await local.purgeSynced(17 * DAY);
    expect(await counts()).toEqual([1, 1, 1, 1, 3]);
    expect(await drafts.getDocument(me, documentId)).toBeUndefined();
  });
});

it("counts a document as synced when its last unsent page is deleted", async () => {
  const documentId = await drafts.createDocument(me, { title: "Autre" });
  const pageId = await drafts.createPage(me, documentId, page);
  await drafts.markApplied(me, [(await drafts.nextBatch(me))[0]?.op_id ?? ""]);
  expect((await drafts.getDocument(me, documentId))?.syncedAt).toBeNull();
  await drafts.deletePage(me, pageId);
  expect((await drafts.getDocument(me, documentId))?.syncedAt).not.toBeNull();
});

describe("whole device", () => {
  it("counts the unsent documents of everyone, then erases everything", async () => {
    await collect();
    await sendAll();
    for (const scope of [me, ...others]) await collect(scope);
    expect(await local.countUnsentDrafts("u1")).toEqual({ total: 3, others: 1 });
    expect(await local.countUnsentDrafts("u2")).toEqual({ total: 3, others: 2 });
    expect(await local.eraseLocalData()).toBe(true);
    expect((await indexedDB.databases()).map((d) => d.name)).not.toContain("kimoko");
    expect(await local.countUnsentDrafts("u1")).toEqual({ total: 0, others: 0 });
    await collect();
    expect(await local.countUnsentDrafts("u1")).toEqual({ total: 1, others: 0 });
  });

  it("remembers two identifiers of the last person, and nothing else", async () => {
    const signedIn = { ...me, accessToken: "secret" };
    await local.rememberPerson(signedIn);
    expect(await db.device.toArray()).toEqual([me]);
    expect(await local.lastPerson()).toEqual(me);
    await local.forgetPerson();
    expect(await local.lastPerson()).toBeNull();
  });

  it("works without IndexedDB, and says when it could not read or erase", async () => {
    vi.spyOn(db.operations, "orderBy").mockImplementation(() => {
      throw new Error("refused");
    });
    vi.spyOn(db, "delete").mockRejectedValueOnce(new Error("refused"));
    expect(await local.countUnsentDrafts("u1")).toBeNull();
    expect(await local.eraseLocalData()).toBe(false);

    vi.stubGlobal("indexedDB", undefined);
    await local.rememberPerson(me);
    await local.purgeSynced();
    expect(await local.lastPerson()).toBeNull();
    expect(await local.countUnsentDrafts("u1")).toEqual({ total: 0, others: 0 });
    expect(await local.eraseLocalData()).toBe(true);
  });
});
