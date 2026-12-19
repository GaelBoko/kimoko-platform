// Start of an import (P4, E7.4): the file is uploaded for the purpose `import` and verified,
// then `POST /imports` creates the import, in a new document or at the end of an existing one
// that is not sealed (R13). Starting an import is a server job: not offered offline.
import { Button } from "@kimoko/ui";
import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { useIdempotencyKey } from "../../api/idempotency";
import { documentErrorKey } from "../documents/errors";
import {
  FileRefused,
  fileUpload,
  mediaTypeOf,
  sha256Of,
  StillChecking,
  type UploadStep,
} from "../documents/upload";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { importRequestErrorKey, useCreateImport } from "./imports";
import { useOnline } from "./useOnline";

export function ImportStart({ documentId }: { documentId?: string | undefined }) {
  const { t } = useTranslation();
  const { api } = useSession();
  const navigate = useNavigate();
  const online = useOnline();
  const id = useId();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [step, setStep] = useState<UploadStep | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [fileId, setFileId] = useState<string | null>(null);
  const task = useRef<ReturnType<typeof fileUpload> | null>(null);
  const abort = useRef<AbortController | null>(null);
  const intent = useIdempotencyKey();
  const create = useCreateImport();
  useEffect(() => () => abort.current?.abort(), []);

  const untitled = documentId === undefined && title.trim() === "";
  const busy = step !== null || create.isPending;

  const send = (verified: string) =>
    create.mutate(
      {
        key: intent.key,
        fileId: verified,
        target:
          documentId === undefined
            ? { title: title.trim(), description: description.trim() || null }
            : { documentId },
      },
      {
        onSuccess: (created) =>
          void navigate({ to: "/imports/$importId", params: { importId: created.id } }),
      },
    );

  const start = async () => {
    if (file === null) return;
    if (fileId !== null) return send(fileId);
    task.current ??= fileUpload({
      api,
      file,
      mediaType: mediaTypeOf(file),
      hash: sha256Of,
      purpose: "import",
    });
    const controller = new AbortController();
    abort.current = controller;
    setFailure(null);
    try {
      const uploaded = await task.current.run(setStep, controller.signal);
      if (controller.signal.aborted) return;
      setFileId(uploaded.fileId);
      setStep(null);
      send(uploaded.fileId);
    } catch (error) {
      if (controller.signal.aborted) return;
      setStep(null);
      setFailure(error);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled, not disabled: a keyboard user keeps the focus.
    if (!online || busy || file === null || untitled) return;
    void start();
  };

  const refused = failure instanceof FileRefused;
  const final = refused || (failure instanceof ApiError && failure.status < 500);
  const failureKey = refused
    ? `blocks.files.refused.${failure.state}`
    : failure instanceof StillChecking
      ? "blocks.files.slow"
      : failure instanceof ApiError
        ? documentErrorKey(failure)
        : failure === null
          ? null
          : "blocks.files.interrupted";
  const createKey = create.error === null ? null : importRequestErrorKey(create.error);
  const message = failureKey ?? createKey;
  const progress =
    step === null
      ? null
      : step.phase === "sending"
        ? t("blocks.files.sending", { done: step.done, total: step.total })
        : t(`blocks.files.${step.phase}`);

  return (
    <section className="register-screen" aria-labelledby={`${id}-heading`}>
      <ScreenTitle id={`${id}-heading`} title={t("imports.title")} />
      <p className="muted">
        {t(documentId === undefined ? "imports.start.intentNew" : "imports.start.intentAppend")}
      </p>
      <form className="register-create stack" onSubmit={submit}>
        {documentId === undefined && (
          <>
            <p className="field">
              <label htmlFor={`${id}-title`}>{t("imports.start.documentTitle")}</label>
              <input
                id={`${id}-title`}
                type="text"
                required
                maxLength={500}
                value={title}
                onChange={(event) => {
                  setTitle(event.target.value);
                  intent.renew();
                }}
              />
            </p>
            <p className="field">
              <label htmlFor={`${id}-description`}>{t("imports.start.description")}</label>
              <textarea
                id={`${id}-description`}
                maxLength={5000}
                value={description}
                onChange={(event) => {
                  setDescription(event.target.value);
                  intent.renew();
                }}
              />
            </p>
          </>
        )}
        <p className="field">
          <label htmlFor={`${id}-file`}>{t("imports.start.file")}</label>
          <input
            id={`${id}-file`}
            type="file"
            aria-describedby={`${id}-accepted`}
            disabled={busy}
            onChange={(event) => {
              task.current = null;
              setFileId(null);
              setFailure(null);
              setFile(event.target.files?.[0] ?? null);
              intent.renew();
              create.reset();
            }}
          />
          <span id={`${id}-accepted`} className="muted">
            {t("imports.start.accepted")}
          </span>
        </p>
        {!online && (
          <p role="status" className="import-offline">
            {t("imports.start.offline")}
          </p>
        )}
        {progress !== null && (
          <p role="status">
            {progress} <progress className="import-progress" aria-label={progress} />
          </p>
        )}
        {message !== null && (
          <p role="alert">
            {t(message)}
            {failure !== null && !final && !refused && ` ${t("imports.start.retryHint")}`}
          </p>
        )}
        <p>
          <Button
            type="submit"
            variant="primary"
            aria-disabled={!online || busy || file === null || untitled}
          >
            {t("imports.start.submit")}
          </Button>
        </p>
      </form>
    </section>
  );
}
