// Decision to lift a doubt (INV-11: a human decides, with a reason). Stays open while sending:
// neither Échap nor « Revenir » close it then (as ArchivePage). A refusal about the reason is
// said under it, another one inside the dialog. Without the network it cannot be confirmed, nor
// tried again (CLAUDE.md §10.1). The reason is kept here: typing draws the dialog only.
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { Button } from "@kimoko/ui";
import { type RefObject, useId, useState } from "react";
import { useTranslation } from "react-i18next";

const REASON_MIN = 10;

export function OverrideDialog({
  open,
  rule,
  target,
  fieldError,
  error,
  pending,
  offline,
  reasonRef,
  returnFocus,
  onReasonChange,
  onClose,
  onConfirm,
  onRetry,
}: {
  open: boolean;
  rule: string;
  target: string;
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
  /** The reason, trimmed, at least `REASON_MIN` characters. */
  onConfirm: (reason: string) => void;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [reason, setReason] = useState("");
  const [tooShort, setTooShort] = useState(false);
  const shownError = tooShort ? "publication.checks.override.errors.length" : fieldError;
  const described = [`${id}-help`, shownError !== null && `${id}-error`].filter(Boolean).join(" ");
  const offlineId = `${id}-offline`;
  const confirm = () => {
    if (pending || offline) return;
    const trimmed = reason.trim();
    // Checked before sending: the server counts the same way (10 to 1000 after trimming).
    if (trimmed.length < REASON_MIN) {
      setTooShort(true);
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
            <h2>{t("publication.checks.override.title", { rule, target })}</h2>
          </AlertDialog.Title>
          <AlertDialog.Description>{t("publication.checks.override.body")}</AlertDialog.Description>
          <p className={shownError === null ? "pub-field" : "pub-field pub-field-error"}>
            <label htmlFor={`${id}-reason`}>
              {t("publication.checks.override.reason")}{" "}
              <span className="pub-req">{t("publication.options.required")}</span>
            </label>
            <span id={`${id}-help`} className="muted block">
              {t("publication.checks.override.reasonHelp")}
            </span>
            <textarea
              id={`${id}-reason`}
              ref={reasonRef}
              rows={4}
              maxLength={1000}
              value={reason}
              placeholder={t("publication.checks.override.reasonPlaceholder")}
              aria-invalid={shownError !== null}
              aria-describedby={described}
              onChange={(event) => {
                setReason(event.target.value);
                setTooShort(false);
                onReasonChange();
              }}
            />
            {shownError !== null && (
              <span id={`${id}-error`} className="pub-error block">
                {t(shownError)}
              </span>
            )}
          </p>
          {error !== null && (
            <div role="alert" className="pub-alert">
              <p>{t(error.key)}</p>
              {error.retry && (
                <Button
                  aria-disabled={offline || pending}
                  aria-describedby={offline ? offlineId : undefined}
                  onClick={() => {
                    if (!offline && !pending) onRetry();
                  }}
                >
                  {t("session.retry")}
                </Button>
              )}
            </div>
          )}
          {offline && (
            <p id={offlineId} className="import-offline">
              {t("publication.offline")}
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
              {t("publication.checks.override.submit")}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
