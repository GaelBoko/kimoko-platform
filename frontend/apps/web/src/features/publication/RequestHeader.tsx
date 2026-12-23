// State of the request and what comes next, in words (no step bar: the states loop, notes.md §1).
// The running checks are announced by the live region of section 4, not here (one region).
import type { ReactNode, RefObject } from "react";
import { useTranslation } from "react-i18next";

import type { RequestRecord } from "./queries";
import { StateBadge } from "./StateBadge";

/** Next step of each state, with its explanation if any. */
const NEXT: Record<string, [string, string | null]> = {
  draft: ["next.draft", "next.draftHelp"],
  awaiting_authorization: ["next.awaiting", null],
  needs_correction: ["next.needsCorrection", null],
  ready: ["next.ready", null],
  rejected: ["next.rejected", "next.rejectedHelp"],
  cancelled: ["next.cancelled", null],
};
const WARN = ["needs_correction", "rejected"];

export function RequestHeader({
  record,
  online,
  offlineId,
  headRef,
  corrections = 0,
  children,
}: {
  record: RequestRecord | undefined;
  online: boolean;
  /** Named by the write buttons, which it explains while offline. */
  offlineId: string;
  /** Takes the focus when what had it is gone (an action done, a request reloaded). */
  headRef: RefObject<HTMLParagraphElement>;
  /** Blocking points still to correct, as the last checks found them (needs_correction). */
  corrections?: number;
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  const state = record?.state ?? "draft";
  const running = state === "authorized" || state === "checking";
  const next = NEXT[state];
  return (
    <div className="pub-head">
      {record !== undefined && (
        <p ref={headRef} tabIndex={-1} className="pub-badge">
          <StateBadge state={record.state} />
        </p>
      )}
      {running && (
        <div className="pub-next">
          <span aria-hidden="true" className="pub-dot" />
          <p>
            <b>{t("publication.next.checking")}</b>
            {t("publication.next.checkingHelp")}
          </p>
        </div>
      )}
      {next !== undefined && (
        <div className={WARN.includes(state) ? "pub-next pub-next-warn" : "pub-next"}>
          <p>
            <span className="muted">{t("publication.next.title")}</span>
            <b>
              {state === "needs_correction" && corrections > 0
                ? t("publication.next.needsCorrectionCount", { count: corrections })
                : t(`publication.${next[0]}`)}
            </b>
            {next[1] !== null && (
              <span className="pub-next-help">{t(`publication.${next[1]}`)}</span>
            )}
          </p>
        </div>
      )}
      {!online && (
        <p id={offlineId} className="import-offline">
          {t("publication.offline")}
        </p>
      )}
      {children}
    </div>
  );
}
