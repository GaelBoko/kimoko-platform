// "Archiver plusieurs pages" (E5.9, H-07): one preview per page, a single confirmation, then one
// request. The server archives page after page and stops at the first failure (ADR 0036).
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";
import { dateFormat } from "../../dateFormat";
import { useSession } from "../session/SessionProvider";

type Page = components["schemas"]["PageOut"];
type Preview = components["schemas"]["ArchivePreviewOut"];
type Result = components["schemas"]["BulkResultOut"];

/** The API takes 50; previews are made one by one and expire after 15 minutes. */
export const BULK_LIMIT = 20;

const KNOWN_ERRORS = [
  "ARCHIVE_PRECHECK_FAILED",
  "ARCHIVE_TOKEN_INVALID",
  "ARCHIVE_TOKEN_STALE",
  "BULK_ORDER_INVALID",
  "DOCUMENT_SEALED",
  "FORBIDDEN_ACTION",
  "NOT_FOUND",
  "PAGE_SEALED",
  "PAGE_TOO_LARGE",
  "PREVIEW_TIMEOUT",
];

function errorKey(code: string | null | undefined): string {
  return code != null && KNOWN_ERRORS.includes(code)
    ? `bulkArchive.errors.${code}`
    : "archiveDialog.errors.generic";
}
const codeFrom = (error: unknown) => (error instanceof ApiError ? error.code : null);

type Checked = { page: Page; preview?: Preview; error?: unknown };

const isReady = (item: Checked) =>
  item.preview?.can_archive === true && item.preview.archive_token !== null;

export function BulkArchive({
  documentId,
  pages,
  onClose,
  onRestoreFocus,
}: {
  documentId: string;
  /** In the order of the screen: it is the order of the numbers. */
  pages: Page[];
  /** `done`: at least one page was archived, the selection no longer stands. */
  onClose: (done: boolean) => void;
  /** Called once the dialog is gone: the focus trap would undo any earlier `focus()`. */
  onRestoreFocus: (done: boolean) => void;
}) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const [items, setItems] = useState<Checked[]>(() => pages.map((page) => ({ page })));
  const [progress, setProgress] = useState<number | null>(null);
  const [reviewed, setReviewed] = useState(false);
  const [missingReview, setMissingReview] = useState(false);
  // One key per set of previews: confirming again after a lost answer replays the batch.
  const [key, setKey] = useState(() => newIdempotencyKey());
  const closed = useRef(false);
  const archived = useRef(false);
  const exit = useRef<HTMLButtonElement>(null);
  const focusExit = useCallback((node: HTMLButtonElement | null) => node?.focus(), []);

  const check = async (list: Page[]) => {
    setReviewed(false);
    setMissingReview(false);
    setKey(newIdempotencyKey());
    setItems(list.map((page) => ({ page })));
    for (const [index, page] of list.entries()) {
      if (closed.current) return;
      setProgress(index + 1);
      let outcome: Checked;
      try {
        const { data, error, response } = await api.POST(
          "/api/v1/pages/{page_id}/archive:preview",
          {
            params: { path: { page_id: page.id } },
          },
        );
        if (data === undefined) throw new ApiError(response.status, codeOf(error));
        outcome = { page, preview: data };
      } catch (error) {
        outcome = { page, error };
      }
      setItems((current) => current.map((item) => (item.page.id === page.id ? outcome : item)));
    }
    setProgress(null);
  };

  const archive = useMutation({
    retry: false,
    mutationFn: async (): Promise<Result[]> => {
      const { data, error, response } = await api.POST(
        "/api/v1/documents/{document_id}/pages:archive",
        {
          params: { path: { document_id: documentId }, header: { [IDEMPOTENCY_HEADER]: key } },
          body: {
            items: items.map((item) => ({
              page_id: item.page.id,
              archive_token: item.preview?.archive_token ?? "",
            })),
            confirm: true,
          },
        },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.results;
    },
    onSuccess: async (results) => {
      if (results.some((result) => result.outcome === "archived")) archived.current = true;
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await queryClient.invalidateQueries({
        queryKey: ["document", activeOrganizationId, documentId],
      });
      await queryClient.invalidateQueries({
        queryKey: ["pages", activeOrganizationId, documentId],
      });
    },
  });

  const results = archive.data;
  const checking = progress !== null;
  const busy = checking || archive.isPending;
  const unready = checking ? 0 : items.filter((item) => !isReady(item)).length;
  const ready = !checking && items.length > 0 && unready === 0;
  const first = items.find((item) => item.preview !== undefined)?.preview?.next_number;
  const done = results?.filter((result) => result.outcome === "archived") ?? [];
  const left =
    results === undefined
      ? []
      : items.filter((item) =>
          results.some((r) => r.page_id === item.page.id && r.outcome !== "archived"),
        );
  const expiry = items
    .map((item) => item.preview?.token_expires_at)
    .filter((value): value is string => value != null)
    .sort()[0];
  const nameOf = (page: Page) => page.title || t("pages.untitled");

  const close = () => {
    closed.current = true;
    onClose(archived.current);
  };
  const confirm = () => {
    if (busy || !ready) return;
    if (!reviewed) return setMissingReview(true);
    archive.mutate();
  };
  const remove = (id: string) => {
    if (busy) return;
    setItems((current) => current.filter((item) => item.page.id !== id));
    setReviewed(false);
    // The button leaves with its page.
    exit.current?.focus();
  };
  const resume = () => {
    const pagesLeft = left.map((item) => item.page);
    archive.reset();
    exit.current?.focus();
    void check(pagesLeft);
  };

  const title =
    results === undefined
      ? t("bulkArchive.title", { count: items.length })
      : left.length === 0
        ? t("bulkArchive.done", { count: done.length })
        : t("bulkArchive.partial", { count: done.length, total: results.length });

  const status = (item: Checked) => {
    const { preview, error, page } = item;
    if (error !== undefined) {
      return <Failure>{t(errorKey(codeFrom(error)))}</Failure>;
    }
    if (preview === undefined) return <p className="muted m-0">{t("bulkArchive.waiting")}</p>;
    if (!isReady(item)) {
      return preview.checks
        .filter((c) => c.outcome !== "passed")
        .map((c) => (
          <Failure key={c.code}>
            {c.message ?? t(`archiveDialog.checks.${c.code}`, { defaultValue: c.code })}
          </Failure>
        ));
    }
    return (
      <>
        <p className="m-0">
          <span aria-hidden="true" className="check-ok">
            ✓{" "}
          </span>
          {t(page.unsourced_accepted ? "bulkArchive.readyUnsourced" : "bulkArchive.ready")}
        </p>
        {preview.preview !== null && (
          <a
            className="archive-link"
            href={preview.preview.pdf_url}
            target="_blank"
            rel="noreferrer"
            aria-label={t("bulkArchive.openPreviewOf", { title: nameOf(page) })}
          >
            {t("bulkArchive.openPreview")}
          </a>
        )}
      </>
    );
  };

  const outcome = (result: Result, page: Page) => {
    if (result.outcome === "archived") {
      return (
        <>
          <p className="m-0">
            <span aria-hidden="true" className="check-ok">
              ✓{" "}
            </span>
            {t("bulkArchive.archived")} · <code>{result.sealed_hash?.slice(0, 8)}…</code>
          </p>
          <Link
            className="archive-link"
            to="/pages/$pageId"
            params={{ pageId: page.id }}
            aria-label={t("bulkArchive.sealOf", { title: nameOf(page) })}
          >
            {t("bulkArchive.seal")}
          </Link>
        </>
      );
    }
    if (result.outcome === "failed") {
      return <Failure>{t(errorKey(result.error?.code))}</Failure>;
    }
    return <p className="muted m-0">{t("bulkArchive.notAttempted")}</p>;
  };

  return (
    <AlertDialog.Root open>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="confirm-overlay" />
        <AlertDialog.Content
          className="archive-dialog"
          // The previews start with the dialog; Radix mounts it once per opening.
          onOpenAutoFocus={(event) => {
            // Radix would focus an `AlertDialog.Cancel`, and this dialog has none.
            event.preventDefault();
            exit.current?.focus();
            closed.current = false;
            void check(pages);
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            onRestoreFocus(archived.current);
          }}
          onEscapeKeyDown={(event) => {
            event.preventDefault();
            if (!archive.isPending) close();
          }}
        >
          <div className="archive-head">
            <div className="archive-folio" aria-hidden="true" />
            <div className="archive-part">
              <AlertDialog.Title asChild>
                <h2>{title}</h2>
              </AlertDialog.Title>
              <AlertDialog.Description className="muted">
                {results === undefined && ready && first !== undefined
                  ? t("bulkArchive.numbers", {
                      count: items.length,
                      first,
                      last: first + items.length - 1,
                    })
                  : t("bulkArchive.order")}
              </AlertDialog.Description>
            </div>
          </div>

          <div className="archive-body">
            <p role="status" className="archive-part m-0 empty:hidden">
              {checking
                ? t("bulkArchive.preparing", { current: progress, total: items.length })
                : archive.isPending
                  ? t("archiveDialog.archiving")
                  : ""}
            </p>
            {archive.error !== null && (
              <div className="archive-part">
                <p role="alert">{t(errorKey(codeFrom(archive.error)))}</p>
              </div>
            )}
            {results === undefined && unready > 0 && (
              <div className="archive-part">
                <p role="alert">{t("bulkArchive.unready", { count: unready })}</p>
              </div>
            )}
            {results !== undefined && (
              <div className="archive-part">
                {left.length === 0 ? (
                  <p role="status" className="archive-done">
                    {t("bulkArchive.allSealed", { count: done.length })}
                  </p>
                ) : (
                  <p role="alert">
                    {t("bulkArchive.stopped", { archived: done.length, left: left.length })}
                  </p>
                )}
              </div>
            )}
            <ol className="bulk-list">
              {items.map((item, index) => {
                const result = results?.find((r) => r.page_id === item.page.id);
                // Before archiving, a foreseen number (dashed); after, only the given ones.
                const number =
                  result !== undefined
                    ? result.number
                    : ready && first !== undefined
                      ? first + index
                      : null;
                return (
                  <li key={item.page.id} className="archive-part">
                    <b
                      aria-hidden="true"
                      className={
                        result?.outcome === "archived" ? "archive-rank is-final" : "archive-rank"
                      }
                    >
                      {number ?? "–"}
                    </b>
                    <h3>
                      {number != null && (
                        <span className="sr-only">{t("bulkArchive.number", { number })} </span>
                      )}
                      {nameOf(item.page)}
                    </h3>
                    {result !== undefined ? outcome(result, item.page) : status(item)}
                    {results === undefined && !checking && !isReady(item) && (
                      <p className="check-links">
                        <Link
                          className="archive-link"
                          to="/pages/$pageId"
                          params={{ pageId: item.page.id }}
                          aria-label={t("bulkArchive.openPageOf", { title: nameOf(item.page) })}
                        >
                          {t("bulkArchive.openPage")}
                        </Link>
                        <button
                          type="button"
                          className="link-button"
                          aria-label={t("bulkArchive.removeOf", { title: nameOf(item.page) })}
                          onClick={() => remove(item.page.id)}
                        >
                          {t("bulkArchive.remove")}
                        </button>
                      </p>
                    )}
                  </li>
                );
              })}
            </ol>
            {results === undefined && ready && (
              <div className="archive-part">
                <p className="archive-warning">
                  {t("bulkArchive.warning", { count: items.length })}
                </p>
                <label className="check-accept">
                  <input
                    type="checkbox"
                    checked={reviewed}
                    onChange={(event) => {
                      setReviewed(event.target.checked);
                      setMissingReview(false);
                    }}
                  />
                  <span>{t("bulkArchive.reviewed", { count: items.length })}</span>
                </label>
                {missingReview && <p role="alert">{t("bulkArchive.reviewFirst")}</p>}
                {expiry !== undefined && (
                  <p className="muted m-0">
                    {t("bulkArchive.validUntil", {
                      time: dateFormat(i18n.language, { timeStyle: "short" }).format(
                        new Date(expiry),
                      ),
                    })}
                  </p>
                )}
              </div>
            )}
          </div>

          <div className="archive-actions">
            {results !== undefined && left.length === 0 ? (
              <Button ref={focusExit} variant="primary" onClick={close}>
                {t("archiveDialog.toWorkshop")}
              </Button>
            ) : (
              <>
                <Button
                  ref={exit}
                  aria-disabled={archive.isPending}
                  onClick={() => !archive.isPending && close()}
                >
                  {results !== undefined
                    ? t("archiveDialog.toWorkshop")
                    : t(ready ? "dialog.cancel" : "archiveDialog.close")}
                </Button>
                {results !== undefined ? (
                  <Button variant="primary" onClick={resume}>
                    {t("bulkArchive.resume", { count: left.length })}
                  </Button>
                ) : ready ? (
                  <>
                    {/* A refused batch needs new previews; a lost answer is simply sent again. */}
                    {archive.error !== null && (
                      <Button
                        aria-disabled={busy}
                        onClick={() => {
                          if (busy) return;
                          archive.reset();
                          void check(items.map((item) => item.page));
                        }}
                      >
                        {t("archiveDialog.recheck")}
                      </Button>
                    )}
                    <Button variant="primary" aria-disabled={busy || !reviewed} onClick={confirm}>
                      {t("bulkArchive.confirm", { count: items.length })}
                    </Button>
                  </>
                ) : (
                  items.length > 0 && (
                    <Button
                      variant="primary"
                      aria-disabled={busy}
                      onClick={() => !busy && void check(items.map((item) => item.page))}
                    >
                      {t("archiveDialog.recheck")}
                    </Button>
                  )
                )}
              </>
            )}
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

function Failure({ children }: { children: string }) {
  return (
    <p className="m-0">
      <span aria-hidden="true" className="check-ko">
        ✕{" "}
      </span>
      <strong>{children}</strong>
    </p>
  );
}
