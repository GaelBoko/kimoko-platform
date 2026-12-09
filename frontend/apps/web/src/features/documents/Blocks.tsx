// Blocks of a page in construction (P2, E4.4): add, edit, move, delete. Every write of a block
// carries the `If-Match` of the **page** and gets its new `ETag` (API-03): the blocks share the
// version of the page with the form above. Files are uploaded first (`FileBlock.tsx`).
import type { components } from "@kimoko/api-private";
import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { documentErrorKey } from "./errors";
import { AddFile, FileContent, type Attachment } from "./FileBlock";
import { editableText, textToDoc } from "./richText";
import { type Citing, Sources } from "./Sources";
import type { Version } from "./version";

type Block = components["schemas"]["BlockOut"];

interface Written {
  etag: string;
  blocks: Block[];
}

const etagOf = (response: Response) => response.headers.get("ETag") ?? "";
const LINK_CODES = ["ALREADY_LINKED", "TOO_MANY", "UNKNOWN_SOURCE"];
const refused = (response: Response, error: unknown) => {
  const fields = (error as { errors?: { code: string }[] } | undefined)?.errors ?? [];
  const field = fields.find(({ code }) => LINK_CODES.includes(code));
  return new ApiError(response.status, field?.code ?? codeOf(error));
};

export function Blocks({
  base,
  onWritten,
  onReload,
}: {
  base: Version;
  onWritten: (written: Written) => void;
  onReload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const intent = useIdempotencyKey();
  const [added, setAdded] = useState("");
  const { record } = base;
  const { blocks } = record;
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

  const save = (block: Block, body: components["schemas"]["BlockPatch"]) =>
    write.mutate(async () => {
      const { data, error, response } = await api.PATCH("/api/v1/blocks/{block_id}", {
        params: { path: { block_id: block.id }, header },
        body,
      });
      if (data === undefined) throw refused(response, error);
      return {
        etag: etagOf(response),
        blocks: blocks.map((item) => (item.id === data.id ? data : item)),
      };
    });

  const move = (index: number, offset: -1 | 1) => {
    const target = index + offset;
    const block = blocks[index];
    if (busy || block === undefined || target < 0 || target >= blocks.length) return;
    const order = blocks.map((item) => item.id);
    order.splice(index, 1);
    order.splice(target, 0, block.id);
    write.mutate(async () => {
      const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/blocks:reorder", {
        params: { path: { page_id: record.id }, header },
        body: { block_ids: order },
      });
      if (data === undefined) throw refused(response, error);
      return { etag: etagOf(response), blocks: data.items };
    });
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

  const uncite = (block: Block, sourceId: string) =>
    write.mutate(async () => {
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
    });

  const remove = (block: Block, number: number) => {
    if (busy || !window.confirm(t("blocks.confirmDelete", { number }))) return;
    write.mutate(async () => {
      const { error, response } = await api.DELETE("/api/v1/blocks/{block_id}", {
        params: { path: { block_id: block.id }, header },
      });
      if (!response.ok) throw refused(response, error);
      return { etag: etagOf(response), blocks: blocks.filter((item) => item.id !== block.id) };
    });
  };

  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{t("blocks.title")}</h2>
      {message !== null && <p role="alert">{t(message)}</p>}
      {stale && (
        <button type="button" onClick={() => void onReload()}>
          {t("documents.edit.reload")}
        </button>
      )}
      {blocks.length === 0 && <p>{t("blocks.empty")}</p>}
      <ol className="members">
        {blocks.map((block, index) => {
          const number = index + 1;
          return (
            <li key={block.id}>
              <h3>{t("blocks.heading", { number, type: t(`blocks.types.${block.type}`) })}</h3>
              {block.type === "text" ? (
                <Content
                  block={block}
                  number={number}
                  editable={editable}
                  busy={busy}
                  onSave={(text) => save(block, { text_content: textToDoc(text) })}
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
                onRemove={(sourceId) => uncite(block, sourceId)}
              />
              {editable && (
                <p>
                  {/* aria-disabled rather than disabled: a keyboard user keeps the focus. */}
                  <button
                    type="button"
                    aria-disabled={busy || index === 0}
                    aria-label={t("blocks.moveUp", { number })}
                    onClick={() => move(index, -1)}
                  >
                    ↑
                  </button>{" "}
                  <button
                    type="button"
                    aria-disabled={busy || index === blocks.length - 1}
                    aria-label={t("blocks.moveDown", { number })}
                    onClick={() => move(index, 1)}
                  >
                    ↓
                  </button>{" "}
                  <button
                    type="button"
                    aria-disabled={busy}
                    aria-label={t("blocks.delete", { number })}
                    onClick={() => remove(block, number)}
                  >
                    {t("pages.deleteShort")}
                  </button>
                </p>
              )}
            </li>
          );
        })}
      </ol>
      {editable && (
        <form onSubmit={add}>
          <p className="field">
            <label htmlFor={`${id}-new`}>{t("blocks.newText")}</label>
            <textarea
              id={`${id}-new`}
              rows={4}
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
          <button type="submit" disabled={busy || added.trim() === ""}>
            {t("blocks.add")}
          </button>
        </form>
      )}
      {editable && <AddFile busy={busy} onAttach={attach} />}
    </section>
  );
}

/** Content of a block. Text is never rendered as HTML (SECURITY_MODEL.md §13.2). */
function Content({
  block,
  number,
  editable,
  busy,
  onSave,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  onSave: (text: string) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const initial = editableText(block.text_content);
  const [text, setText] = useState(initial ?? "");

  if (!editable || initial === null) {
    return (
      <>
        <p className="block-text">{block.text_plain}</p>
        {editable && <p className="muted">{t("blocks.formatted")}</p>}
      </>
    );
  }
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSave(text);
      }}
    >
      <p className="field">
        <label htmlFor={id}>{t("blocks.text", { number })}</label>
        <textarea id={id} rows={4} value={text} onChange={(event) => setText(event.target.value)} />
      </p>
      <button type="submit" disabled={busy || text === initial || text.trim() === ""}>
        {t("blocks.save", { number })}
      </button>
    </form>
  );
}
