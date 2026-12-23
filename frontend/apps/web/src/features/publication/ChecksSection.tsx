// Section 4, "Contrôles" (E10.5b): what the checks found, rule by rule, and what to do. The
// results are the server's; the screen sorts and words them, never shows a code (spec §1).
// Its one live region is mounted as long as the section is: running state, then the outcome of
// a gesture. Refusals go to a separate `role="alert"`.
// Cost (front-perf): the rows are computed once per campaign, language or blocks read; one view
// only is mounted (table or cards); the first `PAGE_SIZE` rows, then more on demand.
import { Button, Unsourced } from "@kimoko/ui";
import { useQueries } from "@tanstack/react-query";
import { memo, type RefObject, useId, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { useSession } from "../session/SessionProvider";
import { ChecksCards } from "./ChecksCards";
import { blockPages, buildRows, type CheckRow, checksView } from "./checks";
import { ChecksTable } from "./ChecksTable";
import { type ArchivedPage, type Block, pageBlocksQuery, type RequestRecord } from "./queries";
import { useMediaQuery } from "./useMediaQuery";

/** Same threshold as the narrow layout of styles.css (`max-width: 40rem`). */
const WIDE = "(min-width: 40.0625rem)";
const PAGE_SIZE = 50;

// Stable, so that TanStack Query keeps the same array while the blocks do not change.
const dataOf = (results: { data: Block[] | undefined }[]) => results.map((result) => result.data);

export const ChecksSection = memo(function ChecksSection({
  record,
  pages,
  online,
  busy,
  canOverride,
  notice,
  alert,
  alertRef,
  headingRef,
  offlineId,
  onOverride,
}: {
  record: RequestRecord | undefined;
  pages: ArchivedPage[];
  online: boolean;
  busy: boolean;
  /** Lifting a doubt can be decided here (needs_correction, and the right to). */
  canOverride: boolean;
  /** Said in the live region: the outcome of the last gesture, or "". */
  notice: string;
  /** i18n key of a refusal shown in the section, or null. */
  alert: string | null;
  alertRef: RefObject<HTMLDivElement>;
  headingRef: RefObject<HTMLHeadingElement>;
  offlineId: string;
  /** Stable: the section is memoized. */
  onOverride: (row: CheckRow, opener: HTMLElement) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const { api, activeOrganizationId } = useSession();
  const wide = useMediaQuery(WIDE, true);
  const [expanded, setExpanded] = useState(false);
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [focusRow, setFocusRow] = useState<number | null>(null);
  const view = checksView(record);
  const run = record?.last_check_run ?? null;

  // Blocks of the pages named by the results, as the scope tree read them: followed in the
  // cache, never requested here (`enabled: false`).
  const pageIds = useMemo(
    () => (view === "results" ? blockPages(run, pages) : []),
    [view, run, pages],
  );
  const blocks = useQueries({
    queries: pageIds.map((pageId) => ({
      ...pageBlocksQuery(api, activeOrganizationId, pageId),
      enabled: false,
    })),
    combine: dataOf,
  });
  const rows = useMemo(() => {
    if (view !== "results" || run === null) return null;
    const known = new Map<string, Block[] | undefined>(
      pageIds.map((pageId, index) => [pageId, blocks[index]]),
    );
    return buildRows(t, run, pages, (pageId) => known.get(pageId));
  }, [t, view, run, pages, pageIds, blocks]);
  const shown = useMemo(
    () => (rows === null ? null : { ...rows, open: rows.open.slice(0, limit) }),
    [rows, limit],
  );

  if (record === undefined || view === "none") return null;

  const running = !online
    ? t("publication.checks.runningOffline")
    : record.state === "authorized" && run === null
      ? t("publication.checks.pending")
      : t("publication.checks.running");
  const live = [view === "running" ? running : "", notice].filter(Boolean).join(" ");
  const lift = (row: CheckRow) =>
    !row.result.overridable || record.state !== "needs_correction"
      ? ("none" as const)
      : canOverride
        ? ("button" as const)
        : ("forbidden" as const);
  const more = rows === null ? 0 : Math.min(PAGE_SIZE, rows.open.length - limit);
  const list = shown !== null && {
    rows: shown,
    expanded,
    onToggle: () => setExpanded(!expanded),
    focusRow,
    lift,
    online,
    busy,
    offlineId,
    onOverride,
  };

  return (
    <section className="pub-sec" aria-labelledby={`${id}-title`}>
      <span className="pub-folio" aria-hidden="true">
        4
      </span>
      <div>
        <h2 id={`${id}-title`} ref={headingRef} tabIndex={-1}>
          {t("publication.checks.title")}
        </h2>
        <p className="muted">{t("publication.checks.help")}</p>
        <p role="status" aria-live="polite" className="pub-live">
          {live}
        </p>
        {alert !== null && (
          <div role="alert" tabIndex={-1} ref={alertRef} className="pub-alert">
            <p>{t(alert)}</p>
          </div>
        )}
        {record.state === "cancelled" && <p>{t("publication.checks.cancelled")}</p>}
        {view === "noRun" && <p>{t("publication.checks.noRun")}</p>}
        {rows !== null && list !== false && (
          <>
            <p className="pub-sum">
              <b>
                {t("publication.checks.summary", {
                  count: rows.summary.passed,
                  total: rows.summary.total,
                })}
                {rows.summary.lifted > 0 &&
                  ` · ${t("publication.checks.summaryLifted", { count: rows.summary.lifted })}`}
              </b>
            </p>
            {record.state === "ready" && <p>{t("publication.checks.ready")}</p>}
            {wide ? (
              <ChecksTable {...list} />
            ) : (
              <ChecksCards {...list} labelledBy={`${id}-title`} />
            )}
            {more > 0 && (
              <p className="pub-fold">
                <Button
                  onClick={() => {
                    setFocusRow(limit);
                    setLimit(limit + PAGE_SIZE);
                  }}
                >
                  {t("publication.checks.showMore", { count: more })}
                </Button>
              </p>
            )}
            {rows.unsourced > 0 && (
              <p className="pub-note">
                {t("publication.checks.unsourced", { count: rows.unsourced })} <Unsourced />
              </p>
            )}
          </>
        )}
      </div>
    </section>
  );
});
