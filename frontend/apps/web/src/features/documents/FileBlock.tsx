// File blocks of a page (P2, E4.7e): upload, verification, attachment, caption and opening.
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useCallback, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { newIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { documentErrorKey } from "./errors";
import {
  ACCEPTED_FILES,
  blockTypeOf,
  FileRefused,
  fileUpload,
  mediaTypeOf,
  sha256Of,
  StillChecking,
  type UploadStep,
} from "./upload";

type Block = components["schemas"]["BlockOut"];

export interface Attachment {
  fileId: string;
  type: "image" | "audio" | "pdf";
  caption: string | null;
  /** `Idempotency-Key` of this attachment. */
  key: string;
}

function useSize() {
  const { i18n } = useTranslation();
  return (bytes: number) => {
    const mega = bytes >= 1_000_000;
    return new Intl.NumberFormat(i18n.language, {
      style: "unit",
      unit: mega ? "megabyte" : "kilobyte",
      maximumFractionDigits: mega ? 1 : 0,
    }).format(mega ? bytes / 1_000_000 : Math.max(1, bytes / 1000));
  };
}

export function AddFile({
  busy,
  onAttach,
}: {
  busy: boolean;
  onAttach: (attachment: Attachment, done: () => void) => void;
}) {
  const { t } = useTranslation();
  const { api } = useSession();
  const size = useSize();
  const id = useId();
  const [file, setFile] = useState<File | null>(null);
  const [caption, setCaption] = useState("");
  const [step, setStep] = useState<UploadStep | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [uploaded, setUploaded] = useState<{ fileId: string; key: string } | null>(null);
  // Choosing another file mounts a new input, which empties it.
  const [round, setRound] = useState(0);
  const task = useRef<ReturnType<typeof fileUpload> | null>(null);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);

  const reset = () => {
    abort.current?.abort();
    task.current = null;
    setFile(null);
    setCaption("");
    setStep(null);
    setFailure(null);
    setUploaded(null);
    setRound((current) => current + 1);
  };

  const attach = (ready: { fileId: string; key: string }) => {
    if (file === null) return;
    onAttach(
      { ...ready, type: blockTypeOf(mediaTypeOf(file)), caption: caption.trim() || null },
      reset,
    );
  };

  const start = async () => {
    if (file === null) return;
    task.current ??= fileUpload({ api, file, mediaType: mediaTypeOf(file), hash: sha256Of });
    const controller = new AbortController();
    abort.current = controller;
    setFailure(null);
    try {
      const { fileId } = await task.current.run(setStep, controller.signal);
      if (!controller.signal.aborted) setUploaded({ fileId, key: newIdempotencyKey() });
    } catch (error) {
      if (!controller.signal.aborted) setFailure(error);
    }
  };

  // The block is added once the file is verified and no other write of the page is running,
  // with the version of the page of that moment, not of the moment the upload started.
  const added = useRef<string | null>(null);
  useEffect(() => {
    if (uploaded === null || busy || added.current === uploaded.key) return;
    added.current = uploaded.key;
    attach(uploaded);
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled, not disabled: a keyboard user keeps the focus.
    if (step === null && file !== null) void start();
  };

  const refused = failure instanceof FileRefused;
  const apiError = failure instanceof ApiError ? documentErrorKey(failure) : null;
  // A 4xx on this file would be answered again: only another file can change it.
  const final = refused || (failure instanceof ApiError && failure.status < 500);
  const message = refused
    ? `blocks.files.refused.${failure.state}`
    : failure instanceof StillChecking
      ? "blocks.files.slow"
      : (apiError ?? "blocks.files.interrupted");

  return (
    <form
      className={step === null ? undefined : "upload-panel"}
      onSubmit={submit}
      aria-labelledby={`${id}-title`}
    >
      <h3 id={`${id}-title`}>{t("blocks.files.add")}</h3>
      {step === null ? (
        <p className="field">
          <label htmlFor={`${id}-file`}>{t("blocks.files.file")}</label>
          <input
            key={round}
            id={`${id}-file`}
            type="file"
            accept={ACCEPTED_FILES}
            aria-describedby={`${id}-accepted`}
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
          <span id={`${id}-accepted`} className="muted">
            {t("blocks.files.accepted")}
          </span>
        </p>
      ) : (
        <p>
          <strong>{file?.name}</strong> · {size(file?.size ?? 0)}
        </p>
      )}
      <p className="field">
        <label htmlFor={`${id}-caption`}>{t("blocks.files.caption")}</label>
        <textarea
          id={`${id}-caption`}
          rows={2}
          value={caption}
          onChange={(event) => setCaption(event.target.value)}
        />
      </p>
      {step !== null && failure === null && uploaded === null && (
        <>
          <p role="status">
            {step.phase === "sending"
              ? t("blocks.files.sending", { done: size(step.done), total: size(step.total) })
              : t(`blocks.files.${step.phase}`)}
          </p>
          <progress
            aria-label={t("blocks.files.progress")}
            {...(step.phase === "checking" ? {} : { value: step.done, max: step.total })}
          />
        </>
      )}
      {failure !== null && <p role="alert">{t(message)}</p>}
      <p className="block-actions">
        {step === null && (
          <Button
            type="submit"
            className="disabled:cursor-default disabled:opacity-50"
            aria-disabled={file === null}
          >
            {t("blocks.files.submit")}
          </Button>
        )}
        {failure !== null && !final && (
          <Button variant="primary" onClick={() => void start()}>
            {t(
              failure instanceof StillChecking ? "blocks.files.checkAgain" : "blocks.files.resume",
            )}
          </Button>
        )}
        {/* The file is verified but the page refused the block: offer to add it again. */}
        {uploaded !== null && !busy && (
          <Button onClick={() => attach(uploaded)}>{t("blocks.files.submit")}</Button>
        )}
        {step !== null && (
          <Button onClick={reset}>
            {t(
              final
                ? "blocks.files.other"
                : failure !== null || uploaded !== null
                  ? "blocks.files.abandon"
                  : "blocks.files.cancel",
            )}
          </Button>
        )}
      </p>
    </form>
  );
}

const ICONS = {
  image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M9 9.500h.01",
  audio: "M5 10v4M9 7v10M13 4v16M17 8v8M21 11v2",
  pdf: "M6 3h9l4 4v14H6zM15 3v4h4M9 14h6M9 17h6",
} as const;
const EXTENSIONS: Record<string, string> = { "audio/mpeg": "MP3", "application/pdf": "PDF" };

/** Short tag shown on the plate: the format, not a file name (the API gives none). */
const extensionOf = (mediaType: string) =>
  EXTENSIONS[mediaType] ?? (mediaType.split("/")[1] ?? "").replace(/^x-/, "").toUpperCase();

export function FileContent({
  pageId,
  block,
  number,
  editable,
  busy,
  onCaption,
}: {
  pageId: string;
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  onCaption: (caption: string | null) => void;
}) {
  const { t } = useTranslation();
  const { api } = useSession();
  const size = useSize();
  const id = useId();
  const [caption, setCaption] = useState(block.caption ?? "");
  const fileId = block.file?.id;
  // The link replaces the button: keyboard users keep their place.
  const focusLink = useCallback((element: HTMLAnchorElement | null) => element?.focus(), []);

  // Each link is logged (`FILE_ACCESSED`) and lives 60 seconds: asked on demand, never ahead.
  const link = useMutation({
    retry: false,
    mutationFn: async () => {
      const { data, error, response } = await api.GET(
        "/api/v1/pages/{page_id}/files/{file_id}:download-url",
        { params: { path: { page_id: pageId, file_id: fileId ?? "" } } },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.url;
    },
  });
  const { data: url, reset } = link;
  useEffect(() => {
    if (url === undefined) return;
    const timer = setTimeout(reset, 60_000);
    return () => clearTimeout(timer);
  }, [url, reset]);
  const linkError = link.error === null ? null : documentErrorKey(link.error);

  const kind = block.type === "text" ? "pdf" : block.type;
  return (
    <>
      <div className="file-spec">
        <div className="file-plate" aria-hidden="true">
          <svg viewBox="0 0 24 24" focusable="false">
            <path d={ICONS[kind]} />
          </svg>
          {block.file !== null && <b>{extensionOf(block.file.media_type)}</b>}
        </div>
        <div className="file-facts">
          {block.file !== null && (
            <p className="file-print">
              {block.file.media_type} · {size(block.file.size_bytes)} ·{" "}
              {t("blocks.files.fingerprint", { value: block.file.sha256.slice(0, 16) })}
            </p>
          )}
          <p>
            {url === undefined ? (
              <Button
                aria-disabled={link.isPending}
                onClick={() => !link.isPending && link.mutate()}
              >
                {t("blocks.files.open", { number })}
              </Button>
            ) : (
              <a href={url} target="_blank" rel="noreferrer" ref={focusLink}>
                {t("blocks.files.link", { number })}
              </a>
            )}
          </p>
          {linkError !== null && <p role="alert">{t(linkError)}</p>}
        </div>
      </div>
      {editable ? (
        <form
          className="file-caption"
          onSubmit={(event) => {
            event.preventDefault();
            if (busy || caption.trim() === (block.caption ?? "")) return;
            onCaption(caption.trim() || null);
          }}
        >
          <p className="field">
            <label htmlFor={id}>{t("blocks.files.blockCaption", { number })}</label>
            <textarea
              id={id}
              rows={2}
              value={caption}
              onChange={(event) => setCaption(event.target.value)}
            />
          </p>
          <Button
            type="submit"
            className="disabled:cursor-default disabled:opacity-50"
            aria-disabled={busy || caption.trim() === (block.caption ?? "")}
          >
            {t("blocks.files.saveCaption", { number })}
          </Button>
        </form>
      ) : (
        block.caption !== null && <p className="file-caption-read">{block.caption}</p>
      )}
    </>
  );
}
