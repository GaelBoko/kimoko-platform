// A decision, with its reason when it asks for one: lift a doubt (E10.5b), withdraw or suspend a
// publication, resume it (none, E12.5b and c). Stays open
// while sending: neither Échap nor « Revenir » close it then (as ArchivePage). A refusal about
// the reason is said under it, another one inside the dialog. Without the network it cannot be
// confirmed, nor tried again (CLAUDE.md §10.1). The reason is kept here only: typing draws the
// dialog alone, and a dialog given another `key` at each opening starts with an empty one.
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { Button } from "@kimoko/ui";
import { type ReactNode, type RefObject, useId, useState } from "react";
import { useTranslation } from "react-i18next";

const REASON_MIN = 10;
const REASON_MAX = 1000;

export interface ReasonTexts {
  title: string;
  /** What the decision does: a sentence, or one element holding a list. */
  body: ReactNode;
  /** The field for the reason; without it, the decision is only confirmed. */
  reason?: {
    label: string;
    help: string;
    placeholder?: string;
    /** Said under the reason when it is too short or too long. */
    length: string;
  };
  submit: string;
  /** Why it cannot be confirmed without the network. */
  offline: string;
}

export function ReasonDialog({
  open,
  texts,
  fieldError,
  error,
  pending,
  offline,
  reasonRef,
  returnFocus,
  onReasonChange,
  onClose,
  onConfirm,
}: {
  open: boolean;
  texts: ReasonTexts;
  /** i18n key of a refusal of the reason by the server, or null. */
  fieldError: string | null;
  /** A refusal said in the dialog, and whether it may be tried again; or null. */
  error: { key: string; retry: boolean } | null;
  pending: boolean;
  offline: boolean;
  reasonRef: RefObject<HTMLTextAreaElement>;
  returnFocus: () => void;
  /** The reason changed: another body, so another `Idempotency-Key`. */
  onReasonChange: () => void;
  onClose: () => void;
  /** The reason, trimmed and of an accepted length, or "" when none is asked; « Réessayer » sends it again. */
  onConfirm: (reason: string) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [reason, setReason] = useState("");
  const [badLength, setBadLength] = useState(false);
  const field = texts.reason;
  const shownError = badLength
    ? (field?.length ?? null)
    : fieldError === null
      ? null
      : t(fieldError);
  const described = [`${id}-help`, shownError !== null && `${id}-error`].filter(Boolean).join(" ");
  const offlineId = `${id}-offline`;
  const confirm = () => {
    if (pending || offline) return;
    if (field === undefined) {
      onConfirm("");
      return;
    }
    const trimmed = reason.trim();
    // Checked before sending, counted as the server does: characters, once trimmed.
    const length = [...trimmed].length;
    if (length < REASON_MIN || length > REASON_MAX) {
      setBadLength(true);
      reasonRef.current?.focus();
      return;
    }
    onConfirm(trimmed);
  };
  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next && !pending) onClose();
      }}
    >
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="confirm-overlay" />
        <AlertDialog.Content
          className="confirm-dialog"
          onOpenAutoFocus={(event) => {
            // Without a reason, Radix gives the focus to « Revenir ».
            if (field === undefined) return;
            event.preventDefault();
            reasonRef.current?.focus();
          }}
          onEscapeKeyDown={(event) => {
            if (pending) event.preventDefault();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            returnFocus();
          }}
        >
          <AlertDialog.Title asChild>
            <h2>{texts.title}</h2>
          </AlertDialog.Title>
          <AlertDialog.Description asChild>
            {typeof texts.body === "string" ? <p>{texts.body}</p> : texts.body}
          </AlertDialog.Description>
          {field !== undefined && (
            <p className={shownError === null ? "pub-field" : "pub-field pub-field-error"}>
              <label htmlFor={`${id}-reason`}>
                {field.label} <span className="pub-req">{t("publication.options.required")}</span>
              </label>
              <span id={`${id}-help`} className="muted block">
                {field.help}
              </span>
              <textarea
                id={`${id}-reason`}
                ref={reasonRef}
                rows={4}
                maxLength={REASON_MAX}
                value={reason}
                // Sent as it is now: not changed meanwhile, but it keeps the focus.
                readOnly={pending}
                placeholder={field.placeholder}
                aria-invalid={shownError !== null}
                aria-describedby={described}
                onChange={(event) => {
                  setReason(event.target.value);
                  setBadLength(false);
                  onReasonChange();
                }}
              />
              {shownError !== null && (
                <span id={`${id}-error`} className="pub-error block">
                  {shownError}
                </span>
              )}
            </p>
          )}
          {error !== null && (
            <div role="alert" className="pub-alert">
              <p>{t(error.key)}</p>
              {error.retry && (
                <Button
                  aria-disabled={offline || pending}
                  aria-describedby={offline ? offlineId : undefined}
                  onClick={confirm}
                >
                  {t("session.retry")}
                </Button>
              )}
            </div>
          )}
          {offline && (
            <p id={offlineId} className="import-offline">
              {texts.offline}
            </p>
          )}
          <div>
            <AlertDialog.Cancel asChild>
              <Button
                aria-disabled={pending}
                onClick={(event) => {
                  // Radix leaves the dialog open when the click is prevented.
                  if (pending) event.preventDefault();
                }}
              >
                {t("publication.checks.override.back")}
              </Button>
            </AlertDialog.Cancel>
            <Button
              variant="primary"
              aria-disabled={pending || offline}
              aria-describedby={offline ? offlineId : undefined}
              onClick={confirm}
            >
              {texts.submit}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
