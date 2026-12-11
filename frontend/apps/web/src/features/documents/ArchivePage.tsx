// "Archiver la page" (E5.9, P3): checks and preview, explicit confirmation, then the seal and the
// citation. Archiving is irreversible: nothing is sent before the preview has been confirmed.
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import type { components } from "@kimoko/api-private";
import { Button, Citation, SealBadge } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";
import { dateFormat } from "../../dateFormat";
import { useSession } from "../session/SessionProvider";
import type { Version } from "./version";

type Preview = components["schemas"]["ArchivePreviewOut"];
type Check = components["schemas"]["CheckOut"];
type Sealed = components["schemas"]["PageSealOut"];

const UNSOURCED_CHECK = "source_or_unsourced_accepted";
/** The preview no longer stands for the page: only a new one can be confirmed. */
const OUTDATED = ["ARCHIVE_TOKEN_STALE", "ARCHIVE_TOKEN_INVALID", "ARCHIVE_PRECHECK_FAILED"];
const KNOWN_ERRORS = [
  ...OUTDATED,
  "DOCUMENT_SEALED",
  "FORBIDDEN_ACTION",
  "NOT_FOUND",
  "PAGE_SEALED",
  "PAGE_TOO_LARGE",
  "PREVIEW_TIMEOUT",
  "VERSION_CONFLICT",
];

function errorKey(error: unknown): string {
  const code = error instanceof ApiError ? error.code : null;
  return code !== null && KNOWN_ERRORS.includes(code)
    ? `archiveDialog.errors.${code}`
    : "archiveDialog.errors.generic";
}

export function ArchivePage({
  base,
  onSaved,
}: {
  base: Version;
  onSaved: (saved: Version) => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <section className="archive-entry" aria-labelledby="archive-entry-title">
      <h2 id="archive-entry-title">{t("archiveDialog.title")}</h2>
      <p className="muted">{t("archiveDialog.intro")}</p>
      <AlertDialog.Root open={open} onOpenChange={setOpen}>
        <AlertDialog.Trigger asChild>
          <Button>{t("archiveDialog.open")}</Button>
        </AlertDialog.Trigger>
        {open && <Dialog base={base} onSaved={onSaved} onClose={() => setOpen(false)} />}
      </AlertDialog.Root>
    </section>
  );
}

function Dialog({
  base,
  onSaved,
  onClose,
}: {
  base: Version;
  onSaved: (saved: Version) => void;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { record } = base;
  const [reviewed, setReviewed] = useState(false);
  const [missingReview, setMissingReview] = useState(false);
  const [detail, setDetail] = useState(false);
  const [fullHash, setFullHash] = useState(false);
  // One key per preview: confirming again after a lost answer replays the first 200.
  const [key, setKey] = useState(() => newIdempotencyKey());
  const target = useRef<string | null>(null);
  const exit = useRef<HTMLButtonElement>(null);
  // The confirm button leaves with the success: the focus goes to the way out.
  const focusExit = useCallback((node: HTMLButtonElement | null) => node?.focus(), []);
  const mutationKey = ["page-write", record.id];

  const preview = useMutation({
    retry: false,
    mutationFn: async (): Promise<Preview> => {
      const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/archive:preview", {
        params: { path: { page_id: record.id } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
  const archive = useMutation({
    mutationKey,
    retry: false,
    mutationFn: async (token: string): Promise<Sealed> => {
      const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/archive", {
        params: { path: { page_id: record.id }, header: { [IDEMPOTENCY_HEADER]: key } },
        body: { archive_token: token, confirm: true },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await queryClient.invalidateQueries({
        queryKey: ["document", activeOrganizationId, record.document_id],
      });
      await queryClient.invalidateQueries({
        queryKey: ["pages", activeOrganizationId, record.document_id],
      });
    },
  });
  const again = () => {
    archive.reset();
    setReviewed(false);
    setMissingReview(false);
    setKey(newIdempotencyKey());
    preview.mutate();
  };
  const acceptUnsourced = useMutation({
    mutationKey,
    // `If-Match`: replaying after a lost answer would report a false conflict.
    retry: false,
    mutationFn: async (): Promise<Version> => {
      const { data, error, response } = await api.PATCH("/api/v1/pages/{page_id}", {
        params: { path: { page_id: record.id }, header: { "If-Match": base.etag } },
        body: { unsourced_accepted: true },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
    onSuccess: (saved) => {
      onSaved(saved);
      // The ticked box leaves the screen: the focus stays on a button of the dialog.
      exit.current?.focus();
      again();
    },
  });

  const sealed = archive.data;
  const result = preview.data;
  const outdated = archive.error instanceof ApiError && OUTDATED.includes(archive.error.code ?? "");
  const failure = acceptUnsourced.error ?? preview.error ?? (outdated ? null : archive.error);
  const busy = preview.isPending || archive.isPending || acceptUnsourced.isPending;
  const refused = result?.checks.filter((check) => check.outcome !== "passed") ?? [];
  const ready = result !== undefined && result.can_archive && result.archive_token !== null;
  const number = sealed?.number ?? result?.next_number;
  const when = (value: string, time: Intl.DateTimeFormatOptions) =>
    dateFormat(i18n.language, time).format(new Date(value));

  const toWorkshop = () =>
    void navigate({ to: "/documents/$documentId", params: { documentId: record.document_id } });
  const close = () => {
    onClose();
    // An archived page can no longer be edited: its editor has nothing left to offer.
    if (sealed !== undefined) toWorkshop();
  };
  const confirm = () => {
    if (busy || !ready) return;
    if (!reviewed) return setMissingReview(true);
    archive.mutate(result.archive_token as string);
  };
  const blockNumber = (id: string) => record.blocks.findIndex((block) => block.id === id) + 1;

  const line = (check: Check) => (
    <li key={check.code}>
      <span aria-hidden="true" className={check.outcome === "passed" ? "check-ok" : "check-ko"}>
        {check.outcome === "passed" ? "✓" : "✕"}
      </span>
      <div>
        {t(`archiveDialog.checks.${check.code}`, { defaultValue: check.code })}
        {check.outcome !== "passed" && (
          <>
            {" · "}
            <strong>{t(`archiveDialog.outcomes.${check.outcome}`)}</strong>
            {check.message != null && <p className="m-0">{check.message}</p>}
            {check.block_ids != null && (
              <p className="check-links">
                {check.block_ids.map((id) => (
                  <button
                    key={id}
                    type="button"
                    className="link-button"
                    onClick={() => {
                      target.current = id;
                      onClose();
                    }}
                  >
                    {t("archiveDialog.goToBlock", { number: blockNumber(id) })}
                  </button>
                ))}
              </p>
            )}
            {check.code === UNSOURCED_CHECK && (
              <label className="check-accept">
                <input
                  type="checkbox"
                  checked={acceptUnsourced.isPending}
                  onChange={() => !busy && acceptUnsourced.mutate()}
                />
                <span>{t("archiveDialog.acceptUnsourced")}</span>
              </label>
            )}
          </>
        )}
        {check.outcome === "passed" && (
          <span className="sr-only"> · {t("archiveDialog.outcomes.passed")}</span>
        )}
      </div>
    </li>
  );

  return (
    <AlertDialog.Portal>
      <AlertDialog.Overlay className="confirm-overlay" />
      <AlertDialog.Content
        className="archive-dialog"
        // The preview starts with the dialog; Radix mounts it once per opening.
        onOpenAutoFocus={() => preview.mutate()}
        onEscapeKeyDown={(event) => {
          event.preventDefault();
          if (!archive.isPending) close();
        }}
        onCloseAutoFocus={(event) => {
          if (target.current === null) return;
          event.preventDefault();
          const block = document.getElementById(`block-${target.current}`);
          block?.focus();
          block?.scrollIntoView?.({ block: "start" });
        }}
      >
        <div className="archive-head">
          <div className="archive-folio" aria-hidden="true">
            {number !== undefined && (
              <b className={sealed === undefined ? "archive-rank" : "archive-rank is-final"}>
                {number}
              </b>
            )}
          </div>
          <div className="archive-part">
            <AlertDialog.Title asChild>
              <h2>
                {sealed === undefined
                  ? t("archiveDialog.title")
                  : t("archiveDialog.done", { number: sealed.number })}
              </h2>
            </AlertDialog.Title>
            <AlertDialog.Description className="muted">
              {record.title || t("pages.untitled")}
              {sealed === undefined && number !== undefined && (
                <> · {t("archiveDialog.willBe", { number })}</>
              )}
            </AlertDialog.Description>
          </div>
        </div>

        <div className="archive-body">
          <p role="status" className="archive-part m-0 empty:hidden">
            {preview.isPending
              ? t("archiveDialog.preparing")
              : archive.isPending
                ? t("archiveDialog.archiving")
                : ""}
          </p>
          {failure !== null && sealed === undefined && (
            <div className="archive-part">
              <p role="alert">{t(errorKey(failure))}</p>
            </div>
          )}
          {outdated && (
            <div className="archive-part">
              <p role="alert">{t(errorKey(archive.error))}</p>
            </div>
          )}

          {sealed !== undefined ? (
            <>
              <div className="archive-part">
                <p role="status" className="archive-done">
                  <SealBadge /> · {t("archiveDialog.sealed")}
                </p>
              </div>
              <div className="archive-part">
                <h3>{t("archiveDialog.seal")}</h3>
                <dl className="archive-facts">
                  <dt>{t("archiveDialog.archivedAt")}</dt>
                  <dd>
                    {when(sealed.seal.archived_at, { dateStyle: "short", timeStyle: "short" })}
                  </dd>
                  <dt>{t("archiveDialog.archivedBy")}</dt>
                  <dd>{sealed.seal.archived_by.display_name}</dd>
                  <dt>{t("archiveDialog.fingerprint")}</dt>
                  <dd>
                    <code>
                      {fullHash ? sealed.seal.sealed_hash : `${sealed.seal.sealed_hash_short}…`}
                    </code>{" "}
                    <button
                      type="button"
                      className="link-button"
                      aria-expanded={fullHash}
                      onClick={() => setFullHash(!fullHash)}
                    >
                      {t(fullHash ? "archiveDialog.hideHash" : "archiveDialog.showHash")}
                    </button>
                  </dd>
                </dl>
              </div>
              <div className="archive-part">
                <h3>{t("archiveDialog.cite")}</h3>
                <Citation identifier={sealed.citation.text} />
              </div>
            </>
          ) : (
            result !== undefined &&
            !preview.isPending &&
            !outdated && (
              <>
                {refused.length > 0 && (
                  <div className="archive-part">
                    <p role="alert">{t("archiveDialog.blocked", { count: refused.length })}</p>
                  </div>
                )}
                {ready && result.preview !== null && (
                  <div className="archive-part">
                    <h3>{t("archiveDialog.preview")}</h3>
                    <a
                      className="archive-link"
                      href={result.preview.pdf_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {t("archiveDialog.openPreview", { count: result.preview.page_count })}
                    </a>
                    <p className="muted m-0">{t("archiveDialog.exact")}</p>
                  </div>
                )}
                <div className="archive-part">
                  <h3>{t("archiveDialog.checksTitle")}</h3>
                  {ready && (
                    <>
                      <p className="m-0">
                        <span aria-hidden="true" className="check-ok">
                          ✓{" "}
                        </span>
                        {t("archiveDialog.allPassed", { count: result.checks.length })}
                      </p>
                      <button
                        type="button"
                        className="link-button"
                        aria-expanded={detail}
                        onClick={() => setDetail(!detail)}
                      >
                        {t(detail ? "archiveDialog.hideDetail" : "archiveDialog.showDetail")}
                      </button>
                    </>
                  )}
                  {(!ready || detail) && (
                    <ul className="archive-checks">
                      {[...refused, ...result.checks.filter((c) => c.outcome === "passed")].map(
                        line,
                      )}
                    </ul>
                  )}
                </div>
                {ready && (
                  <div className="archive-part">
                    <p className="archive-warning">{result.warning_text}</p>
                    <label className="check-accept">
                      <input
                        type="checkbox"
                        checked={reviewed}
                        aria-describedby={missingReview ? "archive-review-missing" : undefined}
                        onChange={(event) => {
                          setReviewed(event.target.checked);
                          setMissingReview(false);
                        }}
                      />
                      <span>{t("archiveDialog.reviewed")}</span>
                    </label>
                    {missingReview && (
                      <p id="archive-review-missing" role="alert">
                        {t("archiveDialog.reviewFirst")}
                      </p>
                    )}
                    {result.token_expires_at !== null && (
                      <p className="muted m-0">
                        {t("archiveDialog.validUntil", {
                          time: when(result.token_expires_at, { timeStyle: "short" }),
                        })}
                      </p>
                    )}
                  </div>
                )}
              </>
            )
          )}
        </div>

        <div className="archive-actions">
          {sealed !== undefined ? (
            <Button ref={focusExit} variant="primary" onClick={close}>
              {t("archiveDialog.toWorkshop")}
            </Button>
          ) : (
            <>
              {/* Radix gives it the focus on opening. */}
              <AlertDialog.Cancel asChild>
                <Button
                  ref={exit}
                  aria-disabled={archive.isPending}
                  onClick={(event) => archive.isPending && event.preventDefault()}
                >
                  {t(ready && !outdated ? "dialog.cancel" : "archiveDialog.close")}
                </Button>
              </AlertDialog.Cancel>
              {ready && !outdated ? (
                <Button variant="primary" aria-disabled={busy || !reviewed} onClick={confirm}>
                  {t("archiveDialog.confirm")}
                </Button>
              ) : (
                <Button variant="primary" aria-disabled={busy} onClick={() => !busy && again()}>
                  {t(outdated ? "archiveDialog.redo" : "archiveDialog.recheck")}
                </Button>
              )}
            </>
          )}
        </div>
      </AlertDialog.Content>
    </AlertDialog.Portal>
  );
}
