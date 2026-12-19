// "Atelier": the pages in construction of a document (P2, H-07): add at the end, move, delete.
// The API shows the drafts the caller may see (R1) and decides every write.
import type { components, PrivateApiClient } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { LoadError } from "../session/LoadError";
import { useSession } from "../session/SessionProvider";
import { type Confirmation, ConfirmDialog } from "./ConfirmDialog";
import { BULK_LIMIT, BulkArchive } from "./BulkArchive";
import { documentErrorKey } from "./errors";
import { formatPageDate } from "./pageDate";

type Page = components["schemas"]["PageOut"];

// Every draft at once: a reorder names them all (`REORDER_SET_MISMATCH` otherwise).
async function readDrafts(api: PrivateApiClient, documentId: string): Promise<Page[]> {
  const read = async (cursor: string | null) => {
    const { data, error, response } = await api.GET("/api/v1/documents/{document_id}/pages", {
      params: {
        path: { document_id: documentId },
        query: { state: "draft", limit: 200, ...(cursor !== null && { cursor }) },
      },
    });
    if (data === undefined) throw new ApiError(response.status, codeOf(error));
    return data;
  };
  let listing = await read(null);
  const items = [...listing.items];
  while (listing.next_cursor !== null) {
    listing = await read(listing.next_cursor);
    items.push(...listing.items);
  }
  return items;
}

export function Workshop({
  documentId,
  primary,
  canArchive,
}: {
  documentId: string;
  primary: boolean;
  canArchive: boolean;
}) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const queryKey = ["pages", activeOrganizationId, documentId];
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const checkButton = useRef<HTMLButtonElement>(null);
  // `null` outside the selection mode of a bulk archiving.
  const [selection, setSelection] = useState<string[] | null>(null);
  const [batch, setBatch] = useState<Page[] | null>(null);
  const drafts = useQuery({
    queryKey,
    enabled: activeOrganizationId !== null,
    queryFn: () => readDrafts(api, documentId),
  });
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey });
    await queryClient.invalidateQueries({
      queryKey: ["document", activeOrganizationId, documentId],
    });
  };

  const reorder = useMutation({
    mutationFn: async ({ order }: { order: string[]; moved: Page; position: number }) => {
      const { data, error, response } = await api.POST(
        "/api/v1/documents/{document_id}/pages:reorder",
        { params: { path: { document_id: documentId } }, body: { draft_page_ids: order } },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
    onSuccess: (items) => queryClient.setQueryData(queryKey, items),
    onError: refresh,
  });

  const remove = useMutation({
    // No automatic retry: the second attempt would answer 404 for a page already deleted.
    retry: false,
    mutationFn: async (page: Page) => {
      const path = { page_id: page.id };
      // The list carries no ETag: read the page, and stop if it changed since it was shown.
      const read = await api.GET("/api/v1/pages/{page_id}", { params: { path } });
      if (read.data === undefined) {
        throw new ApiError(read.response.status, codeOf(read.error));
      }
      if (read.data.updated_at !== page.updated_at) throw new ApiError(412, "VERSION_CONFLICT");
      const { error, response } = await api.DELETE("/api/v1/pages/{page_id}", {
        params: { path, header: { "If-Match": read.response.headers.get("ETag") ?? "" } },
      });
      if (!response.ok) throw new ApiError(response.status, codeOf(error));
    },
    // The button of the deleted page is gone: the focus goes to the title of the list.
    onSuccess: () => heading.current?.focus(),
    onSettled: refresh,
  });

  const items = drafts.data ?? [];
  const busy = reorder.isPending || remove.isPending;
  const failure = reorder.error ?? remove.error;
  const message = failure === null ? null : documentErrorKey(failure);
  const loadError = drafts.error === null ? null : documentErrorKey(drafts.error);
  const nameOf = (page: Page) => page.title || t("pages.untitled");
  const detailsOf = (page: Page) =>
    [
      // R3: an erratum in construction says so in the list.
      page.corrects_page_id !== null && t("erratum.tag"),
      page.section_label,
      formatPageDate(page.date, i18n.language, (year) => t("pages.date.decadeValue", { year })),
      page.author_label,
    ]
      .filter(Boolean)
      .join(" · ");

  const selecting = selection !== null;
  // In the order of the screen, whatever the order of the clicks (`BULK_ORDER_INVALID`).
  const chosen = items.filter((page) => selection?.includes(page.id));
  const toggle = (id: string) =>
    setSelection((current) => {
      if (current === null) return null;
      if (current.includes(id)) return current.filter((other) => other !== id);
      return current.length >= BULK_LIMIT ? current : [...current, id];
    });
  const leaveSelection = () => {
    setSelection(null);
    heading.current?.focus();
  };

  const move = (index: number, offset: -1 | 1) => {
    const target = index + offset;
    const page = items[index];
    if (busy || page === undefined || target < 0 || target >= items.length) return;
    const order = items.map((item) => item.id);
    order.splice(index, 1);
    order.splice(target, 0, page.id);
    remove.reset();
    reorder.mutate({ order, moved: page, position: target + 1 });
  };
  const confirmRemove = (page: Page) => {
    if (busy) return;
    setConfirmation({
      title: t("pages.deleteTitle", { title: nameOf(page) }),
      text: t("pages.deleteText"),
      action: t("pages.deleteConfirm"),
      onConfirm: () => {
        reorder.reset();
        remove.mutate(page);
      },
    });
  };

  return (
    <section className="register-part" aria-labelledby="workshop-title">
      <div className="register-part-head">
        <h2 id="workshop-title" ref={heading} tabIndex={-1}>
          {t("pages.workshop")}
        </h2>
        <p>{t(selecting ? "bulkArchive.choose" : "pages.workshopIntro")}</p>
        {canArchive && !selecting && items.length > 1 && (
          <Button
            className="ml-auto"
            onClick={() => {
              reorder.reset();
              remove.reset();
              setSelection([]);
              heading.current?.focus();
            }}
          >
            {t("bulkArchive.open")}
          </Button>
        )}
      </div>
      {drafts.isLoading && <Loading />}
      {loadError !== null && (
        <LoadError
          error={drafts.error}
          messageKey={loadError}
          onRetry={() => void drafts.refetch()}
        />
      )}
      {message !== null && <p role="alert">{t(message)}</p>}
      {reorder.isSuccess && (
        <p className="register-ok" role="status">
          {t("pages.moved", {
            title: nameOf(reorder.variables.moved),
            position: reorder.variables.position,
          })}
        </p>
      )}
      {drafts.data?.length === 0 && <p className="register-empty">{t("pages.empty")}</p>}
      {items.length > 0 && (
        <ol className="register">
          {items.map((page, index) => (
            <li key={page.id}>
              {/* Dashed: a rank, not a number, which only archiving gives (H-07, INV-2). */}
              <div className="register-folio">
                <b className="register-rank">
                  <span className="sr-only">{t("pages.rank")} </span>
                  {index + 1}
                </b>
              </div>
              {selecting ? (
                <label className="register-entry bulk-choice" htmlFor={`choose-${page.id}`}>
                  <input
                    id={`choose-${page.id}`}
                    type="checkbox"
                    checked={selection.includes(page.id)}
                    disabled={!selection.includes(page.id) && selection.length >= BULK_LIMIT}
                    onChange={() => toggle(page.id)}
                  />
                  <b>{nameOf(page)}</b>
                  <small>{detailsOf(page)}</small>
                </label>
              ) : (
                <div className="register-entry workshop-entry">
                  <div>
                    <Link
                      to="/pages/$pageId"
                      params={{ pageId: page.id }}
                      aria-label={t("pages.edit", { title: nameOf(page) })}
                    >
                      {nameOf(page)}
                    </Link>
                    <p>{detailsOf(page)}</p>
                  </div>
                  <div className="workshop-actions">
                    {/* aria-disabled rather than disabled: a keyboard user keeps the focus. */}
                    <Button
                      aria-disabled={busy || index === 0}
                      aria-label={t("pages.moveUp", { title: nameOf(page) })}
                      onClick={() => move(index, -1)}
                    >
                      ↑
                    </Button>
                    <Button
                      aria-disabled={busy || index === items.length - 1}
                      aria-label={t("pages.moveDown", { title: nameOf(page) })}
                      onClick={() => move(index, 1)}
                    >
                      ↓
                    </Button>
                    <Button
                      variant="link"
                      aria-disabled={busy}
                      aria-label={t("pages.delete", { title: nameOf(page) })}
                      onClick={() => confirmRemove(page)}
                    >
                      {t("pages.deleteShort")}
                    </Button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      {selecting && (
        <div className="bulk-bar">
          <p role="status">{t("bulkArchive.chosen", { count: chosen.length, max: BULK_LIMIT })}</p>
          <Button onClick={leaveSelection}>{t("bulkArchive.leave")}</Button>
          <Button
            ref={checkButton}
            variant={primary ? "primary" : "outline"}
            aria-disabled={chosen.length === 0}
            onClick={() => chosen.length > 0 && setBatch(chosen)}
          >
            {t("bulkArchive.check", { count: chosen.length })}
          </Button>
        </div>
      )}
      {batch !== null && (
        <BulkArchive
          documentId={documentId}
          pages={batch}
          onClose={(done) => {
            setBatch(null);
            if (done) leaveSelection();
          }}
          // Back on the button that opened it, or on the heading once the selection is over.
          onRestoreFocus={(done) => (done ? heading : checkButton).current?.focus()}
        />
      )}
      {drafts.data !== undefined && !selecting && (
        <AddPageForm
          documentId={documentId}
          rank={items.length + 1}
          primary={primary}
          onAdded={refresh}
        />
      )}
      <ConfirmDialog
        request={confirmation}
        onClose={() => setConfirmation(null)}
        returnFocus={heading}
      />
    </section>
  );
}

function Loading() {
  const { t } = useTranslation();
  return (
    <>
      <p className="sr-only" role="status">
        {t("pages.loading")}
      </p>
      <ul className="register register-ghost" aria-hidden="true">
        {[0, 1, 2].map((line) => (
          <li key={line}>
            <div className="register-folio">
              <span />
            </div>
            <div className="register-entry">
              <span />
              <span />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function AddPageForm({
  documentId,
  rank,
  primary,
  onAdded,
}: {
  documentId: string;
  rank: number;
  primary: boolean;
  onAdded: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api } = useSession();
  const id = useId();
  const [title, setTitle] = useState("");
  const intent = useIdempotencyKey();
  const add = useMutation({
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/v1/documents/{document_id}/pages", {
        params: { path: { document_id: documentId }, header: { [IDEMPOTENCY_HEADER]: key } },
        body: { title: title.trim(), unsourced_accepted: false },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: async () => {
      setTitle("");
      intent.renew();
      await onAdded();
    },
  });
  const message = add.error === null ? null : documentErrorKey(add.error);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled, not disabled: the focus stays on the button while sending.
    if (!add.isPending) add.mutate(intent.key);
  };
  return (
    <div className="workshop-add">
      <div className="register-folio" aria-hidden="true">
        <b className="register-rank register-rank-next">{rank}</b>
      </div>
      <form onSubmit={submit}>
        <p className="field">
          <label htmlFor={id}>{t("pages.newTitle")}</label>
          <input
            id={id}
            value={title}
            maxLength={500}
            onChange={(event) => {
              setTitle(event.target.value);
              intent.renew();
            }}
          />
        </p>
        <Button
          type="submit"
          variant={primary ? "primary" : "outline"}
          className="disabled:cursor-default disabled:opacity-50"
          aria-disabled={add.isPending}
        >
          {t("pages.add")}
        </Button>
        <p role="status" className="sr-only">
          {add.isPending ? t("app.working") : ""}
        </p>
        {message !== null && <p role="alert">{t(message)}</p>}
      </form>
    </div>
  );
}
