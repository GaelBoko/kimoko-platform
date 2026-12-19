// "Lire dans le temps" (E8.3): the archived pages of a document, dated ones first from the oldest,
// then the undated ones by number. Order, period and rights are the API's (INV-4): the screen
// neither sorts nor filters.
import type { components } from "@kimoko/api-private";
import { Button, SealBadge } from "@kimoko/ui";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { useOnline } from "../imports/useOnline";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { hasFieldErrors, TimelineError, timelineErrorKey } from "./errors";
import { formatPageDate } from "./pageDate";

type Page = components["schemas"]["PageOut"];

const DAY = "\\d{4}-\\d{2}-\\d{2}";

export function TimelineScreen({ documentId }: { documentId: string }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const online = useOnline();
  const ids = useId();
  const fromField = useRef<HTMLInputElement>(null);
  const container = useRef<HTMLDivElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  // Number of lines shown when more were asked for.
  const asked = useRef<number | null>(null);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [period, setPeriod] = useState({ from: "", to: "" });
  const [reversed, setReversed] = useState(false);
  // Period for which a rejected cursor already restarted the list: once per period.
  const [restarted, setRestarted] = useState<string | null>(null);

  // Same query as the document screen: one shared cache entry.
  const document = useQuery({
    queryKey: ["document", activeOrganizationId, documentId],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/documents/{document_id}", {
        params: { path: { document_id: documentId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
  const sealed = document.data?.state === "sealed";
  const showSeal = document.data !== undefined && !sealed;

  const queryKey = ["timeline", activeOrganizationId, documentId, period.from, period.to];
  const timeline = useInfiniteQuery({
    queryKey,
    enabled: activeOrganizationId !== null && online,
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam }) => {
      const { data, error, response } = await api.GET("/api/v1/documents/{document_id}/timeline", {
        params: {
          path: { document_id: documentId },
          query: {
            ...(period.from !== "" && { from: period.from }),
            ...(period.to !== "" && { to: period.to }),
            ...(pageParam !== null && { cursor: pageParam }),
          },
        },
      });
      if (data === undefined) {
        throw new TimelineError(response.status, codeOf(error), hasFieldErrors(error));
      }
      return data;
    },
    getNextPageParam: (page) => page.next_cursor,
  });

  const items = timeline.data?.pages.flatMap((lot) => lot.items);
  const nextFailed = timeline.isFetchNextPageError;
  const periodKey = `${period.from}|${period.to}`;
  const cursorRejected =
    timeline.isError &&
    timeline.error instanceof ApiError &&
    timeline.error.code === "INVALID_CURSOR";
  const restarting = cursorRejected && restarted !== periodKey;
  const cursorReset = restarted === periodKey;
  // A cursor used with another period is refused (400): start again, once, without it.
  useEffect(() => {
    if (!restarting) return;
    setRestarted(periodKey);
    void queryClient.resetQueries({ queryKey });
    // `queryKey` is rebuilt at each render; `periodKey` names the same period.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restarting, periodKey, queryClient]);

  // A button that leaves the screen must not take the keyboard focus with it.
  useEffect(() => {
    if (asked.current === null || globalThis.document.activeElement !== globalThis.document.body) {
      return;
    }
    if (nextFailed) bottom.current?.querySelector("button")?.focus();
    else if ((items?.length ?? 0) > asked.current) {
      container.current?.querySelectorAll("a")[asked.current]?.focus();
      asked.current = null;
    }
  });
  const loadMore = () => {
    asked.current = items?.length ?? 0;
    void timeline.fetchNextPage();
  };

  const hasPeriod = period.from !== "" || period.to !== "";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!online) return;
    // Both dates are typed as days (AAAA-MM-JJ): text order is date order.
    if (from !== "" && to !== "" && from > to) {
      setReversed(true);
      fromField.current?.focus();
      return;
    }
    setReversed(false);
    setPeriod({ from, to });
  };
  const clear = () => {
    fromField.current?.focus();
    setFrom("");
    setTo("");
    setReversed(false);
    setPeriod({ from: "", to: "" });
  };

  const message =
    timeline.isError && !restarting
      ? timelineErrorKey(timeline.error, nextFailed && !cursorRejected)
      : null;
  // A failed next page is told under the list, which stays; any other failure above it.
  const failure = message !== null && (
    <LoadError
      error={timeline.error}
      messageKey={message}
      onRetry={() => (nextFailed ? loadMore() : void timeline.refetch())}
    />
  );

  // The first undated page of every batch loaded so far: the API puts them after the dated ones.
  const firstUndated = items?.findIndex((page) => page.date.precision === "undated") ?? -1;
  const dated = items === undefined ? [] : firstUndated < 0 ? items : items.slice(0, firstUndated);
  const undated = items === undefined || firstUndated < 0 ? [] : items.slice(firstUndated);
  const empty = items?.length === 0;
  const datedId = `${ids}-dated`;
  const undatedId = `${ids}-undated`;
  const hintId = `${ids}-hint`;
  const errorId = `${ids}-error`;

  return (
    <section className="register-screen" aria-labelledby={`${ids}-title`}>
      <Link to="/documents/$documentId" params={{ documentId }}>
        <span aria-hidden="true" className="mr-1">
          ←
        </span>
        {t("timeline.back")}
      </Link>
      <div className="register-top">
        <ScreenTitle id={`${ids}-title`} title={t("timeline.title")} />
      </div>
      <p>{t("timeline.intro")}</p>
      <form role="search" className="register-filters timeline-filters" onSubmit={submit}>
        <div className="timeline-field">
          <label>
            {t("timeline.from")}
            <input
              ref={fromField}
              type="date"
              value={from}
              pattern={DAY}
              aria-invalid={reversed}
              aria-describedby={reversed ? `${hintId} ${errorId}` : hintId}
              onChange={(event) => {
                setFrom(event.target.value);
                setReversed(false);
              }}
            />
          </label>
          {reversed && (
            <p id={errorId} className="timeline-error" role="alert">
              {t("timeline.errors.VALIDATION_ERROR")}
            </p>
          )}
        </div>
        <div className="timeline-field">
          <label>
            {t("timeline.to")}
            <input
              type="date"
              value={to}
              pattern={DAY}
              aria-describedby={hintId}
              onChange={(event) => {
                setTo(event.target.value);
                setReversed(false);
              }}
            />
          </label>
        </div>
        <p id={hintId} className="timeline-hint">
          {t("timeline.periodHint")}
        </p>
        <p className="timeline-actions">
          <Button type="submit" aria-disabled={!online}>
            {t("timeline.apply")}
          </Button>
          {(hasPeriod || from !== "" || to !== "") && !(empty && hasPeriod) && (
            <Button type="button" variant="outline" onClick={clear}>
              {t("timeline.clear")}
            </Button>
          )}
        </p>
      </form>

      {!online && <p role="status">{t("timeline.offline")}</p>}
      {cursorReset && <p role="status">{t("timeline.cursorReset")}</p>}
      {timeline.isLoading && <Loading />}
      {!nextFailed && failure}
      {empty && (
        <div className="register-empty">
          <p>{t(hasPeriod ? "timeline.noMatch" : "timeline.empty")}</p>
          {hasPeriod && (
            <Button variant="outline" onClick={clear}>
              {t("timeline.clear")}
            </Button>
          )}
        </div>
      )}
      {items !== undefined && items.length > 0 && (
        <>
          <p className="sr-only" role="status">
            {t("timeline.count", { count: items.length })}
          </p>
          <div ref={container}>
            {dated.length > 0 && (
              <>
                {undated.length > 0 && (
                  <h2 id={datedId} className="timeline-group">
                    {t("timeline.datedHeading")}
                  </h2>
                )}
                <PageList
                  pages={dated}
                  labelledBy={undated.length > 0 ? datedId : undefined}
                  showSeal={showSeal}
                />
              </>
            )}
            {undated.length > 0 && (
              <>
                <h2 id={undatedId} className="timeline-group">
                  {t("timeline.undatedHeading")}
                </h2>
                <p className="timeline-hint-line">{t("timeline.undatedHint")}</p>
                <PageList pages={undated} labelledBy={undatedId} showSeal={showSeal} />
              </>
            )}
          </div>
        </>
      )}
      {nextFailed && <div ref={bottom}>{failure}</div>}
      {timeline.hasNextPage && !nextFailed && (
        <p className="register-more">
          <Button
            // `aria-disabled` keeps the keyboard focus on the button while it loads.
            aria-disabled={timeline.isFetchingNextPage}
            onClick={() => {
              if (!timeline.isFetchingNextPage) loadMore();
            }}
          >
            {t(timeline.isFetchingNextPage ? "timeline.moreLoading" : "timeline.more")}
          </Button>
        </p>
      )}
    </section>
  );
}

function Loading() {
  const { t } = useTranslation();
  return (
    <>
      <p className="sr-only" role="status">
        {t("timeline.loading")}
      </p>
      <ul className="register register-ghost" aria-hidden="true">
        {[0, 1, 2].map((line) => (
          <li key={line}>
            <div className="register-folio">
              <span />
            </div>
            <div className="register-entry">
              <span />
              <span />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function PageList({
  pages,
  labelledBy,
  showSeal,
}: {
  pages: Page[];
  labelledBy: string | undefined;
  showSeal: boolean;
}) {
  return (
    <ol className="register" aria-labelledby={labelledBy}>
      {pages.map((page) => (
        <PageLine key={page.id} page={page} showSeal={showSeal} />
      ))}
    </ol>
  );
}

function PageLine({ page, showSeal }: { page: Page; showSeal: boolean }) {
  const { t, i18n } = useTranslation();
  const written = formatPageDate(page.date, i18n.language, (year) =>
    t("pages.date.decadeValue", { year }),
  );
  const date =
    written === null ? (
      t("pages.date.precisions.undated")
    ) : page.date.precision === "day" && page.date.start ? (
      <time dateTime={page.date.start}>{written}</time>
    ) : (
      written
    );
  return (
    <li>
      <div className="register-folio">
        <span className="sr-only">{t("timeline.page")} </span>
        <b>{page.number}</b>
      </div>
      <div className="register-entry">
        <Link to="/pages/$pageId" params={{ pageId: page.id }}>
          {page.title || t("pages.untitled")}
        </Link>
        <p>
          <span>{date}</span>
          {page.section_label !== null && page.section_label !== "" && (
            <span>{page.section_label}</span>
          )}
          {page.author_label !== null && page.author_label !== "" && (
            <span>{page.author_label}</span>
          )}
          {page.corrects_page_id !== null && <span>{t("timeline.erratum")}</span>}
          {showSeal && (
            <span className="register-state register-state-fixed">
              <SealBadge />
            </span>
          )}
        </p>
      </div>
    </li>
  );
}
