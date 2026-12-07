// File blocks of a page (P2, E4.7e): upload, verification, attachment, caption and opening.
import type { components } from "@kimoko/api-private";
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
    if (step === null) void start();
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
    <form onSubmit={submit} aria-labelledby={`${id}-title`}>
      <h4 id={`${id}-title`}>{t("blocks.files.add")}</h4>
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
          {file?.name} · {size(file?.size ?? 0)}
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
      {step === null && (
        <button type="submit" disabled={file === null}>
          {t("blocks.files.submit")}
        </button>
      )}
      {failure !== null && !final && (
        <button type="button" onClick={() => void start()}>
          {t(failure instanceof StillChecking ? "blocks.files.checkAgain" : "blocks.files.resume")}
        </button>
      )}
      {/* The file is verified but the page refused the block: offer to add it again. */}
      {uploaded !== null && !busy && (
        <button type="button" onClick={() => attach(uploaded)}>
          {t("blocks.files.submit")}
        </button>
      )}{" "}
      {step !== null && (
        <button type="button" onClick={reset}>
          {t(
            final
              ? "blocks.files.other"
              : failure !== null || uploaded !== null
                ? "blocks.files.abandon"
                : "blocks.files.cancel",
          )}
        </button>
      )}
    </form>
  );
}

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

  return (
    <>
      {block.file !== null && (
        <p className="muted">
          {block.file.media_type} · {size(block.file.size_bytes)} ·{" "}
          {t("blocks.files.fingerprint", { value: block.file.sha256.slice(0, 16) })}
        </p>
      )}
      <p>
        {url === undefined ? (
          <button type="button" disabled={link.isPending} onClick={() => link.mutate()}>
            {t("blocks.files.open", { number })}
          </button>
        ) : (
          <a href={url} target="_blank" rel="noreferrer" ref={focusLink}>
            {t("blocks.files.link", { number })}
          </a>
        )}
      </p>
      {linkError !== null && <p role="alert">{t(linkError)}</p>}
      {editable ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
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
          <button type="submit" disabled={busy || caption.trim() === (block.caption ?? "")}>
            {t("blocks.files.saveCaption", { number })}
          </button>
        </form>
      ) : (
        block.caption !== null && <p>{block.caption}</p>
      )}
    </>
  );
}
