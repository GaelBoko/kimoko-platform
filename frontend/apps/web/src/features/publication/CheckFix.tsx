// "Que faire" of a check result, shared by the table and the cards: the message, the way to the
// page or block concerned, and the decision to lift a doubt when it can be taken here.
import { Button } from "@kimoko/ui";
import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import type { CheckRow } from "./checks";

export interface FixProps {
  /** Lifting a doubt: offered, said to be reserved, or nothing. */
  lift: (row: CheckRow) => "button" | "forbidden" | "none";
  online: boolean;
  busy: boolean;
  offlineId: string;
  onOverride: (row: CheckRow, opener: HTMLElement) => void;
}

export function CheckFix({
  row,
  lift,
  online,
  busy,
  offlineId,
  onOverride,
}: FixProps & {
  row: CheckRow;
}) {
  const { t } = useTranslation();
  const mode = lift(row);
  return (
    <>
      <p className="pub-fix">{row.fix}</p>
      {(row.link !== null || mode !== "none") && (
        <p className="pub-fix-actions">
          {row.link !== null && (
            <Link
              to="/pages/$pageId"
              params={{ pageId: row.link.pageId }}
              {...(row.link.blockId !== undefined && { hash: `block-${row.link.blockId}` })}
              className="pub-link"
            >
              {row.link.label}
            </Link>
          )}
          {mode === "button" && (
            <Button
              aria-label={t("publication.checks.override.actionLabel", {
                rule: row.ruleName,
                target: row.targetLabel,
              })}
              aria-disabled={!online || busy}
              aria-describedby={online ? undefined : offlineId}
              onClick={(event) => {
                if (online && !busy) onOverride(row, event.currentTarget);
              }}
            >
              {t("publication.checks.override.action")}
            </Button>
          )}
          {mode === "forbidden" && (
            <span className="muted">{t("publication.checks.override.forbidden")}</span>
          )}
        </p>
      )}
    </>
  );
}
