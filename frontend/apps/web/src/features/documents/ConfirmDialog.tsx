// Confirmation of a removal or of a loss (front-design-system). Opened by a button that is not a Radix
// trigger, so the focus is given back to it here.
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { Button } from "@kimoko/ui";
import { type RefObject, useId, useRef } from "react";
import { useTranslation } from "react-i18next";

export interface Confirmation {
  title: string;
  text: string;
  action: string;
  /** "Annuler" unless told otherwise. */
  cancel?: string;
  onConfirm: () => void;
}

export function ConfirmDialog({
  request,
  onClose,
  returnFocus,
  confirmDisabledReason,
}: {
  request: Confirmation | null;
  onClose: () => void;
  /** Where the focus goes when the opener is gone, because what it removed answered first. */
  returnFocus?: RefObject<HTMLElement | null>;
  /** When set, the action cannot be confirmed now: said in the dialog, the dialog stays open. */
  confirmDisabledReason?: string | undefined;
}) {
  const { t } = useTranslation();
  const opener = useRef<HTMLElement | null>(null);
  const reasonId = useId();
  const disabled = confirmDisabledReason !== undefined;
  return (
    <AlertDialog.Root
      open={request !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      {request !== null && (
        <AlertDialog.Portal>
          <AlertDialog.Overlay className="confirm-overlay" />
          <AlertDialog.Content
            className="confirm-dialog"
            // Runs before the dialog takes the focus: the opener still has it.
            onOpenAutoFocus={() => {
              opener.current = document.activeElement as HTMLElement | null;
            }}
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              (opener.current?.isConnected ? opener.current : returnFocus?.current)?.focus();
            }}
          >
            <AlertDialog.Title asChild>
              <h2>{request.title}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description>{request.text}</AlertDialog.Description>
            {disabled && (
              <p id={reasonId} className="import-offline">
                {confirmDisabledReason}
              </p>
            )}
            <div>
              <AlertDialog.Cancel asChild>
                <Button>{request.cancel ?? t("dialog.cancel")}</Button>
              </AlertDialog.Cancel>
              <AlertDialog.Action asChild>
                <Button
                  variant="primary"
                  aria-disabled={disabled || undefined}
                  aria-describedby={disabled ? reasonId : undefined}
                  onClick={(event) => {
                    // Radix closes the dialog unless the click is prevented.
                    if (disabled) event.preventDefault();
                    else request.onConfirm();
                  }}
                >
                  {request.action}
                </Button>
              </AlertDialog.Action>
            </div>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      )}
    </AlertDialog.Root>
  );
}
