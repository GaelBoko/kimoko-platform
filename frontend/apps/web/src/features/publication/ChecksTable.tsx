// Check results as a table (wider than 40rem; the cards take over below). The rules all passed
// are folded in their own group, opened by a button. The table scrolls sideways in its own
// region when it cannot fit, reachable with the keyboard.
import { Button } from "@kimoko/ui";
import { type RefObject, useEffect, useId, useRef } from "react";
import { useTranslation } from "react-i18next";

import { CheckFix, type FixProps } from "./CheckFix";
import type { CheckRow, CheckRows } from "./checks";
import { OutcomeBadge } from "./OutcomeBadge";

export interface ListProps extends FixProps {
  rows: CheckRows;
  expanded: boolean;
  onToggle: () => void;
  /** Index of the first row just shown by « Afficher… »: it takes the focus. */
  focusRow: number | null;
}

const COLUMNS = ["rule", "severity", "outcome", "target", "fix"];

export function FoldButton({
  count,
  expanded,
  controls,
  onToggle,
}: {
  count: number;
  expanded: boolean;
  controls: string;
  onToggle: () => void;
}) {
  const { t } = useTranslation();
  return (
    <p className="pub-fold">
      <Button variant="quiet" aria-expanded={expanded} aria-controls={controls} onClick={onToggle}>
        {expanded
          ? t("publication.checks.hidePassed")
          : t("publication.checks.showPassed", { count })}
      </Button>
    </p>
  );
}

/** The element of the row to focus, focused when `focusRow` names a new row. */
export function useFocusRow<T extends HTMLElement>(focusRow: number | null): RefObject<T> {
  const ref = useRef<T>(null);
  useEffect(() => {
    if (focusRow !== null) ref.current?.focus();
  }, [focusRow]);
  return ref;
}

export function ChecksTable({ rows, expanded, onToggle, focusRow, ...fix }: ListProps) {
  const { t } = useTranslation();
  const foldId = useId();
  const focused = useFocusRow<HTMLTableCellElement>(focusRow);
  const line = (row: CheckRow, index: number, first = false) => (
    <tr key={index}>
      <th scope="row" {...(first && { ref: focused, tabIndex: -1 })}>
        {row.ruleName}
      </th>
      <td>{row.severityLabel}</td>
      <td>
        <OutcomeBadge outcome={row.outcome} />
      </td>
      <td>{row.targetLabel}</td>
      <td>
        <CheckFix row={row} {...fix} />
      </td>
    </tr>
  );
  return (
    <>
      <div
        className="pub-checks-table"
        role="region"
        aria-label={t("publication.checks.caption")}
        // QA 7: the table may overflow between 40rem and about 50rem (buttons, links); a
        // scrolling region must be reachable with the keyboard (axe scrollable-region-focusable).
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
      >
        <table>
          <caption className="sr-only">{t("publication.checks.caption")}</caption>
          <thead>
            <tr>
              {COLUMNS.map((column) => (
                <th key={column} scope="col">
                  {t(`publication.checks.col.${column}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{rows.open.map((row, index) => line(row, index, index === focusRow))}</tbody>
          {rows.passedRules.length > 0 && (
            <tbody id={foldId} hidden={!expanded}>
              {rows.passedRules.map((row, index) => line(row, index))}
            </tbody>
          )}
        </table>
      </div>
      {rows.passedRules.length > 0 && (
        <FoldButton
          count={rows.passedRules.length}
          expanded={expanded}
          controls={foldId}
          onToggle={onToggle}
        />
      )}
    </>
  );
}
