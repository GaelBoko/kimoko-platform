// Blocks of a page in construction (P2, E4.4): add, edit, move, delete. Every write of a block
// carries the `If-Match` of the **page** and gets its new `ETag` (API-03): the blocks share the
// version of the page with the form above. Files are uploaded first (`FileBlock.tsx`).
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { type Confirmation, ConfirmDialog } from "./ConfirmDialog";
import { Marked } from "../search/Marked";
import { cut, markedRanges, type Passage } from "../search/passages";
import { PageConsents } from "./Rights";
import { documentErrorKey } from "./errors";
import { useBlockAnchor } from "./blockAnchor";
import { AddFile, FileContent, type Attachment } from "./FileBlock";
import { editableText, textToDoc } from "./richText";
import type { TrustChange } from "./Qualify";
import { type Citing, Sources } from "./Sources";
import type { Version } from "./version";

type Block = components["schemas"]["BlockOut"];

interface Written {
  etag: string;
  blocks: Block[];
}

const NO_PASSAGES: Passage[] = [];
const etagOf = (response: Response) => response.headers.get("ETag") ?? "";
const LINK_CODES = ["ALREADY_LINKED", "TOO_MANY", "UNKNOWN_SOURCE", "UNCHANGED"];
const refused = (response: Response, error: unknown) => {
  const fields = (error as { errors?: { code: string }[] } | undefined)?.errors ?? [];
  const field = fields.find(({ code }) => LINK_CODES.includes(code));
  return new ApiError(response.status, field?.code ?? codeOf(error));
};

export function Blocks({
  base,
  primary,
  onWritten,
  onReload,
  passages = NO_PASSAGES,
}: {
  passages?: Passage[] | undefined;
  base: Version;
  /** The add button is the primary action while the page sheet is closed. */
  primary: boolean;
  onWritten: (written: Written) => void;
  onReload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const intent = useIdempotencyKey();
  const [added, setAdded] = useState("");
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const newText = useRef<HTMLTextAreaElement>(null);
  // A live region that stays in the page: what it says is read when its text changes.
  const [notice, setNotice] = useState("");
  const { record } = base;
  const { blocks } = record;
  useBlockAnchor(blocks);
  const editable = record.can.edit === true;
  const header = { "If-Match": base.etag };
  const mutationKey = ["page-write", record.id];
  // One write at a time on a page: a second one would still carry the previous ETag.
  const busy = useIsMutating({ mutationKey }) > 0;

  const write = useMutation({
    mutationKey,
    // No automatic retry: replaying after a lost answer would report a false conflict.
    retry: false,
    mutationFn: (operation: () => Promise<Written>) => operation(),
    onSuccess: async (written) => {
      onWritten(written);
      await queryClient.invalidateQueries({
        queryKey: ["pages", activeOrganizationId, record.document_id],
      });
    },
  });
  // Status and validation (R19, H-35): not an `If-Match` write, but it changes what the page says.
  // The page is read again, never guessed: its blocks and its `ETag` are those of the server.
  const trust = useMutation({
    mutationKey,
    retry: false,
    mutationFn: async ({ block, body, key }: { block: Block; body: TrustChange; key: string }) => {
      const sent = await api.POST("/api/v1/blocks/{block_id}/trust", {
        params: { path: { block_id: block.id }, header: { [IDEMPOTENCY_HEADER]: key } },
        body,
      });
      const read = await api.GET("/api/v1/pages/{page_id}", {
        params: { path: { page_id: record.id } },
      });
      const fresh =
        read.data === undefined ? null : { etag: etagOf(read.response), blocks: read.data.blocks };
      if (sent.data === undefined) {
        // A refusal often means the block changed since the page was read (H-35).
        if (fresh !== null) onWritten(fresh);
        throw refused(sent.response, sent.error);
      }
      const { trust: now } = sent.data;
      return (
        fresh ?? {
          etag: base.etag,
          blocks: blocks.map((item) => (item.id === block.id ? { ...item, trust: now } : item)),
        }
      );
    },
    onSuccess: async (written, { block }) => {
      onWritten(written);
      await queryClient.invalidateQueries({
        queryKey: ["trust-history", activeOrganizationId, block.id],
      });
    },
  });
  const qualify = (block: Block) => (body: TrustChange, key: string) =>
    trust.mutateAsync({ block, body, key }).then(() => undefined);

  const code = write.error instanceof ApiError ? write.error.code : null;
  const stale = code === "VERSION_CONFLICT" || code === "REORDER_SET_MISMATCH";
  const message =
    write.error === null
      ? null
      : code === "REORDER_SET_MISMATCH"
        ? "blocks.reorderMismatch"
        : documentErrorKey(write.error);

  const add = (event: FormEvent) => {
    event.preventDefault();
    if (busy || added.trim() === "") return;
    write.mutate(
      async () => {
        const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/blocks", {
          params: {
            path: { page_id: record.id },
            header: { ...header, [IDEMPOTENCY_HEADER]: intent.key },
          },
          body: {
            type: "text",
            text_content: textToDoc(added),
            sensitivity: "none",
            sacred_archive_requested: false,
          },
        });
        if (data === undefined) throw refused(response, error);
        return { etag: etagOf(response), blocks: [...blocks, data] };
      },
      {
        onSuccess: () => {
          setAdded("");
          intent.renew();
          setNotice(t("blocks.added", { number: blocks.length + 1 }));
          // The button turns off with the empty field: the focus goes back to the field.
          newText.current?.focus();
        },
      },
    );
  };

  const attach = ({ fileId, type, caption, key }: Attachment, done: () => void) =>
    write.mutate(
      async () => {
        const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/blocks", {
          params: {
            path: { page_id: record.id },
            header: { ...header, [IDEMPOTENCY_HEADER]: key },
          },
          body: {
            type,
            file_id: fileId,
            caption,
            sensitivity: "none",
            sacred_archive_requested: false,
          },
        });
        if (data === undefined) throw refused(response, error);
        return { etag: etagOf(response), blocks: [...blocks, data] };
      },
      { onSuccess: done },
    );

  const save = (block: Block, body: components["schemas"]["BlockPatch"], done?: () => void) =>
    write.mutate(
      async () => {
        const { data, error, response } = await api.PATCH("/api/v1/blocks/{block_id}", {
          params: { path: { block_id: block.id }, header },
          body,
        });
        if (data === undefined) throw refused(response, error);
        return {
          etag: etagOf(response),
          blocks: blocks.map((item) => (item.id === data.id ? data : item)),
        };
      },
      done === undefined ? undefined : { onSuccess: done },
    );

  // Consents have their own endpoints: the page is read again for what it says of them.
  const reread = async () => {
    const read = await api.GET("/api/v1/pages/{page_id}", {
      params: { path: { page_id: record.id } },
    });
    if (read.data !== undefined)
      onWritten({ etag: etagOf(read.response), blocks: read.data.blocks });
  };

  const move = (index: number, offset: -1 | 1) => {
    const target = index + offset;
    const block = blocks[index];
    if (busy || block === undefined || target < 0 || target >= blocks.length) return;
    const order = blocks.map((item) => item.id);
    order.splice(index, 1);
    order.splice(target, 0, block.id);
    write.mutate(
      async () => {
        const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/blocks:reorder", {
          params: { path: { page_id: record.id }, header },
          body: { block_ids: order },
        });
        if (data === undefined) throw refused(response, error);
        return { etag: etagOf(response), blocks: data.items };
      },
      // The block keeps the focus but changes number: say where it is now.
      { onSuccess: () => setNotice(t("blocks.moved", { number: target + 1 })) },
    );
  };

  // The cited source changes the block: its list and whether it is "Non sourcé" (R18).
  const withSources = (block: Block, sources: Block["sources"]) =>
    blocks.map((item) =>
      item.id === block.id ? { ...item, sources, unsourced: sources.length === 0 } : item,
    );

  const cite = (block: Block, body: Citing, key: string, done: () => void) =>
    write.mutate(
      async () => {
        const { data, error, response } = await api.POST("/api/v1/blocks/{block_id}/sources", {
          params: {
            path: { block_id: block.id },
            header: { ...header, [IDEMPOTENCY_HEADER]: key },
          },
          body,
        });
        if (data === undefined) throw refused(response, error);
        return { etag: etagOf(response), blocks: withSources(block, [...block.sources, data]) };
      },
      { onSuccess: done },
    );

  const uncite = (block: Block, sourceId: string, done: () => void) =>
    write.mutate(
      async () => {
        const { error, response } = await api.DELETE(
          "/api/v1/blocks/{block_id}/sources/{source_id}",
          { params: { path: { block_id: block.id, source_id: sourceId }, header } },
        );
        if (!response.ok) throw refused(response, error);
        // The server may also reset the validation of the block (H-35): read it rather than guess.
        // The ETag stays that of the removal, so that a change made elsewhere still answers 412.
        const read = await api.GET("/api/v1/pages/{page_id}", {
          params: { path: { page_id: record.id } },
        });
        const left = block.sources.filter((source) => source.id !== sourceId);
        return { etag: etagOf(response), blocks: read.data?.blocks ?? withSources(block, left) };
      },
      { onSuccess: done },
    );

  const remove = (block: Block, number: number) => {
    if (busy) return;
    setConfirmation({
      title: t("blocks.deleteTitle", { number }),
      text: t("blocks.deleteText"),
      action: t("blocks.deleteConfirm"),
      onConfirm: () =>
        write.mutate(
          async () => {
            const { error, response } = await api.DELETE("/api/v1/blocks/{block_id}", {
              params: { path: { block_id: block.id }, header },
            });
            if (!response.ok) throw refused(response, error);
            return {
              etag: etagOf(response),
              blocks: blocks.filter((item) => item.id !== block.id),
            };
          },
          // The button of the deleted block is gone: the focus goes to the title of the list.
          { onSuccess: () => heading.current?.focus() },
        ),
    });
  };

  return (
    <section className="register-part" aria-labelledby={`${id}-title`}>
      <div className="register-part-head">
        <h2 id={`${id}-title`} ref={heading} tabIndex={-1}>
          {t("blocks.title")}
        </h2>
        <p>{t("blocks.intro")}</p>
      </div>
      {message !== null && <p role="alert">{t(message)}</p>}
      <p role="status" className="register-ok m-0 empty:hidden">
        {notice}
      </p>
      {stale && (
        <p>
          <Button onClick={() => void onReload()}>{t("documents.edit.reload")}</Button>
        </p>
      )}
      <PageConsents
        pageId={record.id}
        editable={editable}
        confirm={setConfirmation}
        onChanged={reread}
      />
      {blocks.length === 0 && <p className="register-empty">{t("blocks.empty")}</p>}
      {blocks.length > 0 && (
        <ol className="register">
          {blocks.map((block, index) => {
            const number = index + 1;
            return (
              <li key={block.id} id={`block-${block.id}`} tabIndex={-1}>
                <div className="register-folio">
                  <b className="register-rank">
                    <span className="sr-only">{t("blocks.rank")} </span>
                    {number}
                  </b>
                </div>
                <div className="block-body">
                  <div className="block-line">
                    <h3>
                      {t("blocks.heading", { number, type: t(`blocks.types.${block.type}`) })}
                    </h3>
                    {editable && (
                      <>
                        {/* aria-disabled rather than disabled: a keyboard user keeps the focus. */}
                        <Button
                          aria-disabled={busy || index === 0}
                          aria-label={t("blocks.moveUp", { number })}
                          onClick={() => move(index, -1)}
                        >
                          ↑
                        </Button>
                        <Button
                          aria-disabled={busy || index === blocks.length - 1}
                          aria-label={t("blocks.moveDown", { number })}
                          onClick={() => move(index, 1)}
                        >
                          ↓
                        </Button>
                        <Button
                          variant="link"
                          aria-disabled={busy}
                          aria-label={t("blocks.delete", { number })}
                          onClick={() => remove(block, number)}
                        >
                          {t("pages.deleteShort")}
                        </Button>
                      </>
                    )}
                  </div>
                  {block.type === "text" ? (
                    <Content
                      block={block}
                      number={number}
                      editable={editable}
                      busy={busy}
                      passages={passages}
                      landHere={passages[0]?.blockId === block.id}
                      onSave={(text) =>
                        save(block, { text_content: textToDoc(text) }, () =>
                          setNotice(t("blocks.saved", { number: index + 1 })),
                        )
                      }
                    />
                  ) : (
                    <FileContent
                      pageId={record.id}
                      block={block}
                      number={number}
                      editable={editable}
                      busy={busy}
                      onCaption={(caption) => save(block, { caption })}
                    />
                  )}
                  <Sources
                    block={block}
                    number={number}
                    editable={editable}
                    busy={busy}
                    onCite={(body, key, done) => cite(block, body, key, done)}
                    onRemove={(sourceId, done) => uncite(block, sourceId, done)}
                    confirm={setConfirmation}
                    onQualify={qualify(block)}
                    onSensitivity={(change, done) => save(block, change, done)}
                    onChanged={reread}
                  />
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {editable && (
        <div className="block-compose">
          <div className="register-folio" aria-hidden="true">
            <b className="register-rank register-rank-next">{blocks.length + 1}</b>
          </div>
          <div className="block-body">
            <form onSubmit={add}>
              <p className="field">
                <label htmlFor={`${id}-new`}>{t("blocks.newText")}</label>
                <textarea
                  ref={newText}
                  id={`${id}-new`}
                  className="block-prose"
                  rows={3}
                  value={added}
                  aria-describedby={`${id}-hint`}
                  onChange={(event) => {
                    setAdded(event.target.value);
                    intent.renew();
                  }}
                />
                <span id={`${id}-hint`} className="muted">
                  {t("blocks.hint")}
                </span>
              </p>
              <Button
                type="submit"
                variant={primary ? "primary" : "outline"}
                aria-disabled={busy || added.trim() === ""}
              >
                {t("blocks.add")}
              </Button>
            </form>
            <hr className="block-rule" />
            <AddFile busy={busy} onAttach={attach} />
          </div>
        </div>
      )}
      <ConfirmDialog
        request={confirmation}
        onClose={() => setConfirmation(null)}
        returnFocus={heading}
      />
    </section>
  );
}

/** Content of a block. Text is never rendered as HTML (SECURITY_MODEL.md §13.2). */
function Content({
  block,
  number,
  editable,
  busy,
  passages,
  landHere,
  onSave,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  passages: Passage[];
  landHere: boolean;
  onSave: (text: string) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const initial = editableText(block.text_content);
  const [text, setText] = useState(initial ?? "");

  const plain = block.text_plain ?? "";
  const mine = passages.filter((passage) => passage.blockId === block.id);
  const marked = markedRanges(plain, mine);
  // The passage found is shown read-only, also above the editing field.
  const found = marked.length > 0 && (
    <p className="block-text">
      <Marked segments={cut(plain, 0, plain.length, marked)} landHere={landHere} />
    </p>
  );

  if (!editable || initial === null) {
    return (
      <>
        {found || <p className="block-text">{block.text_plain}</p>}
        {editable && <p className="muted">{t("blocks.formatted")}</p>}
      </>
    );
  }
  return (
    <>
      {found && (
        <>
          <p className="muted">{t("search.passageFound")}</p>
          {found}
        </>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          // aria-disabled, not disabled: a keyboard user keeps the focus (and the key press is ignored).
          if (busy || text === initial || text.trim() === "") return;
          onSave(text);
        }}
      >
        <p className="field">
          <label htmlFor={id} className="sr-only">
            {t("blocks.text", { number })}
          </label>
          <textarea
            id={id}
            className="block-prose"
            rows={4}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </p>
        <Button type="submit" aria-disabled={busy || text === initial || text.trim() === ""}>
          {t("blocks.save", { number })}
        </Button>
      </form>
    </>
  );
}
