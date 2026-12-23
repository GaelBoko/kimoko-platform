// Confirmation of "Autoriser la publication": a recap, no second box (notes.md §1). Stays open
// while sending; a refusal is said inside it. The focus goes back to the opener. Without the
// network it cannot be confirmed (CLAUDE.md §10.1).
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { Button } from "@kimoko/ui";
import { type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";

import { DECLARATION_VERSION } from "./constants";

export interface Recap {
  document: string;
  scope: string;
  /** Blocks left out by default, as the server last counted them; null before its answer. */
  forcedOut: number | null;
  license: string;
  download: string;
}

export function AuthorizeDialog({
  open,
  recap,
  pending,
  offline,
  error,
  returnFocus,
  onClose,
  onConfirm,
}: {
  open: boolean;
  recap: Recap;
  pending: boolean;
  offline: boolean;
  error: ReactNode;
  returnFocus: () => void;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const { t } = useTranslation();
  const offlineId = useId();
  const rows: [string, string][] = [
    ["document", recap.document],
    ["scope", recap.scope],
    [
      "forcedOut",
      recap.forcedOut === null
        ? t("publication.scope.summaryPending")
        : t("publication.confirm.authorize.forcedOutCount", { count: recap.forcedOut }),
    ],
    ["license", recap.license],
    ["download", recap.download],
    [
      "declaration",
      t("publication.confirm.authorize.declarationAccepted", { version: DECLARATION_VERSION }),
    ],
  ];
  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="confirm-overlay" />
        <AlertDialog.Content
          className="confirm-dialog"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            returnFocus();
          }}
        >
          <AlertDialog.Title asChild>
            <h2>{t("publication.confirm.authorize.title")}</h2>
          </AlertDialog.Title>
          <dl className="archive-facts">
            {rows.map(([key, value]) => (
              <div key={key} className="contents">
                <dt>{t(`publication.confirm.authorize.recap.${key}`)}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <AlertDialog.Description>
            {t("publication.confirm.authorize.help")}
          </AlertDialog.Description>
          {error}
          {offline && (
            <p id={offlineId} className="import-offline">
              {t("publication.offline")}
            </p>
          )}
          <div>
            <AlertDialog.Cancel asChild>
              <Button>{t("publication.confirm.authorize.back")}</Button>
            </AlertDialog.Cancel>
            <Button
              variant="primary"
              aria-disabled={pending || offline}
              aria-describedby={offline ? offlineId : undefined}
              onClick={() => {
                if (!pending && !offline) onConfirm();
              }}
            >
              {t("publication.confirm.authorize.confirm")}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
