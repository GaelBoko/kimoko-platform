// Confirmation of a removal (front-design-system). Opened by a button that is not a Radix
// trigger, so the focus is given back to it here.
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { Button } from "@kimoko/ui";
import { type RefObject, useRef } from "react";
import { useTranslation } from "react-i18next";

export interface Confirmation {
  title: string;
  text: string;
  action: string;
  onConfirm: () => void;
}

export function ConfirmDialog({
  request,
  onClose,
  returnFocus,
}: {
  request: Confirmation | null;
  onClose: () => void;
  /** Where the focus goes when the opener is gone, because what it removed answered first. */
  returnFocus?: RefObject<HTMLElement | null>;
}) {
  const { t } = useTranslation();
  const opener = useRef<HTMLElement | null>(null);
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
            <div>
              <AlertDialog.Cancel asChild>
                <Button>{t("dialog.cancel")}</Button>
              </AlertDialog.Cancel>
              <AlertDialog.Action asChild>
                <Button variant="primary" onClick={request.onConfirm}>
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
