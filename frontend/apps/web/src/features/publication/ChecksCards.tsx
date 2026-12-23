// Check results as cards (narrower than 40rem): the same rows in the same order as the table,
// one item each; the rules all passed folded in a list of their own.
import { useId } from "react";

import { CheckFix } from "./CheckFix";
import type { CheckRow } from "./checks";
import { FoldButton, type ListProps, useFocusRow } from "./ChecksTable";
import { OutcomeBadge } from "./OutcomeBadge";

export function ChecksCards({
  rows,
  expanded,
  onToggle,
  focusRow,
  labelledBy,
  ...fix
}: ListProps & { labelledBy: string }) {
  const foldId = useId();
  const focused = useFocusRow<HTMLHeadingElement>(focusRow);
  const card = (row: CheckRow, index: number, first = false) => (
    <li key={index}>
      <h3 {...(first && { ref: focused, tabIndex: -1 })}>{row.ruleName}</h3>
      <p className="muted">
        {row.severityLabel} · {row.targetLabel}
      </p>
      <p>
        <OutcomeBadge outcome={row.outcome} />
      </p>
      <CheckFix row={row} {...fix} />
    </li>
  );
  return (
    <div className="pub-checks-cards">
      <ul aria-labelledby={labelledBy}>
        {rows.open.map((row, index) => card(row, index, index === focusRow))}
      </ul>
      {rows.passedRules.length > 0 && (
        <>
          <ul id={foldId} aria-labelledby={labelledBy} hidden={!expanded}>
            {rows.passedRules.map((row, index) => card(row, index))}
          </ul>
          <FoldButton
            count={rows.passedRules.length}
            expanded={expanded}
            controls={foldId}
            onToggle={onToggle}
          />
        </>
      )}
    </div>
  );
}
