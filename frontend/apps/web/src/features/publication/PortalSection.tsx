// "Sur le portail" (E12.5a): what the public has of the document now, read only. Every state
// comes from the API; the reason of a suspension or a withdrawal is there only if it gives it.
import { Button, buttonVariants } from "@kimoko/ui";
import { type ReactNode, type RefObject, useRef } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, shouldRetry } from "../../api/client";
import { dateFormat } from "../../dateFormat";
import { LoadError } from "../session/LoadError";
import { KeepFocus, useSecondFactorFocus } from "./KeepFocus";
import { useLifecycle } from "./lifecycle";
import { useLicenseLabel } from "./OptionsSection";
import {
  afterRefusal,
  isActive,
  isNotFound,
  type Outcome,
  pageRuns,
  type usePortal,
} from "./portal";
import { usePublicationOptions } from "./PublicationOptions";
import type { Publication } from "./queries";
import { fromRequest } from "./scope";
import { StateBadge } from "./StateBadge";

/** "12 pages : 1 à 4 et 6 à 13. Page 3 : en partie." */
function PublishedPages({ pages }: { pages: Publication["pages"] }) {
  const { t, i18n } = useTranslation();
  const list = (items: string[]) =>
    new Intl.ListFormat(i18n.language, { type: "conjunction" }).format(items);
  const live = pages.filter((page) => page.withdrawn_at === null);
  if (live.length === 0) return t("publication.live.pagesNone");
  const runs = pageRuns(pages).map(([from, to]) =>
    from === to ? String(from) : t("publication.live.pagesRun", { from, to }),
  );
  const partial = live
    .filter((page) => !page.is_full_page)
    .map((page) => page.number)
    .sort((a, b) => a - b);
  return (
    <>
      {t("publication.live.pagesList", { count: live.length, numbers: list(runs) })}
      {partial.length > 0 &&
        ` ${t("publication.live.pagesPartial", { count: partial.length, numbers: list(partial.map(String)) })}`}
    </>
  );
}

/** The second-factor banner says what to do. */
const isMfa = (error: unknown) => error instanceof ApiError && error.code === "MFA_REQUIRED";

/** A failed read: "check your connection" only when trying again may help. */
function Failure({
  query,
  messageKey,
  finalKey,
  focus,
}: {
  query: { error: unknown; refetch: () => unknown };
  messageKey: string;
  finalKey: string;
  focus: RefObject<HTMLElement>;
}) {
  const again = shouldRetry(0, query.error);
  return (
    // Keyed: a second answer that takes the button away gives its focus back too.
    <KeepFocus key={String(again)} to={focus}>
      <LoadError
        error={query.error}
        messageKey={again ? messageKey : finalKey}
        onRetry={() => void query.refetch()}
      />
    </KeepFocus>
  );
}

export function PortalSection({
  documentId,
  portal,
  announced,
  mayPrepare,
  titleRef,
  online,
  primary,
  badgeRef,
  next,
  outcome,
  onOutcome,
}: {
  documentId: string;
  portal: ReturnType<typeof usePortal>;
  /** The publication came while the screen was read: its state is announced. */
  announced: boolean;
  /** The caller may prepare a new request, and has none under way. */
  mayPrepare: boolean;
  /** The title of the screen: takes the focus of the section, if it goes with it. */
  titleRef: RefObject<HTMLHeadingElement>;
  online: boolean;
  /** The link to the portal is the primary action, unless a request below has its own. */
  primary: boolean;
  /** Takes the focus from the state of the request, which the section replaces. */
  badgeRef: RefObject<HTMLParagraphElement> | undefined;
  /** The way to the request to come, when the screen does not already show it. */
  next: ReactNode;
  /** What became of the last action. */
  outcome: Outcome | null;
  onOutcome: (outcome: Outcome | null) => void;
}) {
  const { t, i18n } = useTranslation();
  const licenseLabel = useLicenseLabel();
  const { detail, list, event } = portal;
  const refusal = afterRefusal(outcome, portal);
  // What was read before a refusal, or of a publication not found any more, is not shown.
  const record = refusal.stale || isNotFound(detail.error) ? undefined : detail.data?.record;
  const date = (iso: string) =>
    dateFormat(i18n.language, { dateStyle: "long" }).format(new Date(iso));
  const failed = refusal.stale
    ? null
    : detail.isError
      ? detail
      : list.isError && list.data === undefined
        ? list
        : null;
  const mfa = failed !== null && isMfa(failed.error);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const refusedRef = useRef<HTMLDivElement>(null);
  const stillMfa = isMfa(refusal.failed?.error);
  useSecondFactorFocus(
    mfa || stillMfa || (event.isError && isMfa(event.error)),
    headingRef,
    titleRef,
    refusedRef,
  );
  const offlineId = "pub-portal-offline";
  const lifecycle = useLifecycle({
    documentId,
    record,
    online,
    primary,
    offlineId,
    headingRef,
    refusedRef,
    onOutcome,
  });
  const options = usePublicationOptions({
    documentId,
    record,
    portal,
    online,
    offlineId,
    headingRef,
    refusedRef,
    onOutcome,
  });
  // The form takes the place of the facts and of the other actions.
  const reading = options.form === null;
  const { resume, suspend, withdraw } = lifecycle.buttons;

  const state = record?.state;
  // Said as long as it is true: the state may change again, elsewhere.
  const done =
    outcome?.what === "done" && outcome.id === record?.id && outcome.state === state
      ? outcome.action
      : null;
  const active = record !== undefined && isActive(record);
  const url = record?.public_url ?? "";
  const linked = state === "published" && /^https?:\/\//.test(url);
  const endedAt = {
    published: null,
    suspended: event.data?.at ?? null,
    withdrawn: event.data?.at ?? record?.ended_at ?? null,
    expired: record?.ended_at ?? record?.expires_at ?? null,
  }[state ?? "published"];
  const facts: [string, ReactNode][] =
    record === undefined
      ? []
      : [
          [t("publication.options.publicTitle"), record.public_title],
          [t("publication.live.published"), date(record.published_at)],
        ];
  if (endedAt !== null) facts.push([t(`publication.live.${state}`), date(endedAt)]);
  if (record !== undefined && event.data?.reason != null) {
    facts.push([t("publication.live.reason"), event.data.reason]);
  }
  if (state === "published") {
    facts.push([t("publication.live.pages"), <PublishedPages pages={record?.pages ?? []} />]);
  }
  if (active) {
    facts.push(
      [
        t("publication.options.license"),
        record.license === null
          ? t("publication.options.licenseNone")
          : licenseLabel(record.license),
      ],
      [
        t("publication.options.download.label"),
        t(`publication.options.download.${record.download_terms}`),
      ],
    );
    if (record.expires_at !== null) {
      facts.push([t("publication.options.expires"), date(record.expires_at)]);
    }
    // Pages archived later never go with a selection, whatever the option says: "included" is
    // said only of a scope that was read.
    const { request } = portal;
    if (
      request === undefined
        ? !record.include_future_pages
        : fromRequest(request).mode !== "selection"
    ) {
      facts.push([
        t("publication.live.future"),
        t(`publication.live.${record.include_future_pages ? "futureIn" : "futureOut"}`),
      ]);
    }
  }
  const linkClass = buttonVariants({ variant: primary ? "primary" : "outline" });

  // The second-factor banner says what to do; nothing to add.
  if (record === undefined && mfa && !refusal.refused) return null;
  return (
    <KeepFocus to={titleRef}>
      <section className="pub-portal" aria-labelledby="pub-portal-title">
        <h2 id="pub-portal-title" ref={headingRef} tabIndex={-1}>
          {t("publication.live.title")}
        </h2>
        {record !== undefined && (
          <p ref={badgeRef} tabIndex={-1} className="pub-badge">
            <StateBadge state={record.state} />
          </p>
        )}
        {/* Always there: a live region announces what comes into it. */}
        <div role="status">
          {done !== null && (
            <p className="register-ok">
              {t(
                `publication.live.${done}.${done === "options" && state === "suspended" ? "doneSuspended" : "done"}`,
              )}
            </p>
          )}
          {done === null && announced && state === "published" && (
            <span className="sr-only">{`${t("publication.live.title")} : ${t("publication.states.published")}`}</span>
          )}
        </div>
        {refusal.refused && (
          <div role="alert" tabIndex={-1} ref={refusedRef} className="pub-alert">
            <p>
              {refusal.gone
                ? t("publication.live.notFound")
                : outcome?.what === "forbidden"
                  ? t("publication.live.forbidden")
                  : [
                      t("publication.live.changed"),
                      !refusal.stale && t("publication.live.changedNow"),
                      refusal.failed !== undefined && t("publication.live.changedUnread"),
                    ]
                      .filter(Boolean)
                      .join(" ")}
            </p>
            {refusal.failed !== undefined && shouldRetry(0, refusal.failed.error) && (
              <KeepFocus to={refusedRef}>
                <Button
                  onClick={() => {
                    void list.refetch();
                    void detail.refetch();
                  }}
                >
                  {t("session.retry")}
                </Button>
              </KeepFocus>
            )}
          </div>
        )}
        {!online && !refusal.gone && reading && (
          <p id={offlineId} className="import-offline">
            {t(`publication.live.${record === undefined ? "offlineUnread" : "offline"}`)}
          </p>
        )}
        {record === undefined && failed === null && online && !refusal.gone && !refusal.failed && (
          <p role="status">{t("publication.loading")}</p>
        )}
        {failed !== null && !mfa && (
          <Failure
            query={failed}
            messageKey="publication.live.error"
            finalKey="publication.live.notFound"
            focus={headingRef}
          />
        )}
        {state === "suspended" && (
          <div className="pub-next pub-next-warn">
            <p>
              <b>{t("publication.live.suspendedNote")}</b>
              {t("publication.live.suspendedHelp")}
              {/* Whoever has just suspended it may resume it, before the API says so again. */}
              {record?.can.resume === false &&
                done !== "suspend" &&
                ` ${t("publication.live.suspendedByAdmin")}`}
            </p>
          </div>
        )}
        {options.form}
        {reading && facts.length > 0 && (
          <dl className="archive-facts">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        )}
        {reading && record !== undefined && event.isError && !isMfa(event.error) && (
          <Failure
            query={event}
            messageKey="publication.live.reasonError"
            finalKey="publication.live.reasonUnavailable"
            focus={headingRef}
          />
        )}
        {record !== undefined && !active && (
          <div className="pub-next">
            <p>
              <b>{t("publication.live.endedNote")}</b>
              {mayPrepare && t("publication.live.endedHelp")}
            </p>
          </div>
        )}
        {reading && (linked || resume || options.button || suspend || withdraw) && (
          <div className="pub-actions">
            {linked && (
              <KeepFocus to={headingRef}>
                {online ? (
                  <a href={url} target="_blank" rel="noreferrer noopener" className={linkClass}>
                    {t("publication.live.open")}
                    <span className="sr-only"> {t("publication.live.newTab")}</span>
                  </a>
                ) : (
                  // Not an anchor: nothing to open without the network.
                  <span
                    role="link"
                    tabIndex={0}
                    aria-disabled="true"
                    aria-describedby={offlineId}
                    className={linkClass}
                  >
                    {t("publication.live.open")}
                  </span>
                )}
              </KeepFocus>
            )}
            {resume}
            {options.button}
            {suspend}
            {withdraw}
          </div>
        )}
        {lifecycle.dialog}
        {!refusal.stale && next}
      </section>
    </KeepFocus>
  );
}
