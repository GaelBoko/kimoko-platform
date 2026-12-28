// Entry of the document screen towards its publication: what is on the portal, for whoever reads
// the document (E12.5a); for its author, the latest request or the way to prepare one
// (E10.5a). Never the primary action of the document screen.
import { buttonVariants } from "@kimoko/ui";
import { Link } from "@tanstack/react-router";
import { useRef } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, shouldRetry } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { KeepFocus, useSecondFactorFocus } from "./KeepFocus";
import { isActive, requestUnderWay } from "./portal";
import { useLatestRequest, usePublicationOf } from "./queries";
import { StateBadge } from "./StateBadge";

export function LatestRequest({
  documentId,
  canPrepare,
}: {
  documentId: string;
  /** Only the author prepares a request (`publication.request`). */
  canPrepare: boolean;
}) {
  const { t } = useTranslation();
  // The same box while read and after: it takes the focus of a "Réessayer" that goes.
  const boxRef = useRef<HTMLDivElement>(null);
  const published = usePublicationOf(documentId);
  const latest = useLatestRequest(documentId, canPrepare);
  const mfa = published.error instanceof ApiError && published.error.code === "MFA_REQUIRED";
  useSecondFactorFocus(mfa, boxRef);
  const waits = (query: { isPending: boolean; fetchStatus: string }) =>
    query.isPending && query.fetchStatus !== "paused";
  // While read, the line holds the place of a state and its link, laid out as they will be (one
  // line, or two under 40rem): the screen does not move when they come (CLS).
  if (waits(published) || (canPrepare && waits(latest))) {
    return (
      <div ref={boxRef} tabIndex={-1} className="pub-entry">
        <p className="pub-latest" aria-hidden="true">
          <span className="pub-state pub-ghost">{" "}</span>
          <span className="pub-ghost pub-ghost-link" />
        </p>
      </div>
    );
  }
  const publication = published.data ?? null;
  const underWay = requestUnderWay(latest.data, publication);
  // An unreadable list still leaves the way to the screen, which says what goes wrong. While a
  // publication is active there is nothing to prepare: it is withdrawn first.
  const prepare =
    canPrepare && underWay === null && (publication === null || !isActive(publication));
  // Said only when both lists say so.
  const none = published.data === null && (!canPrepare || latest.data === null);
  return (
    <div ref={boxRef} tabIndex={-1} className="pub-entry">
      {(publication !== null || none || prepare) && (
        <p className="pub-latest">
          {publication !== null && (
            <>
              <StateBadge state={publication.state} />
              <Link
                to="/documents/$documentId/publication"
                params={{ documentId }}
                // Once it is over, the address without a request is the form of a new one.
                search={
                  canPrepare && !isActive(publication) ? { request: publication.request_id } : {}
                }
              >
                {t("publication.live.see")}
              </Link>
            </>
          )}
          {none && (
            <span className="muted">
              {t("publication.empty.noRequest")}
              {canPrepare && ` ${t("publication.empty.noRequestHelp")}`}
            </span>
          )}
          {prepare && (
            <Link
              to="/documents/$documentId/publication"
              params={{ documentId }}
              search={{}}
              className={buttonVariants({ variant: "outline" })}
            >
              {t("publication.actions.prepare")}
            </Link>
          )}
        </p>
      )}
      {!canPrepare && published.isError && publication === null && !mfa && (
        <KeepFocus to={boxRef}>
          <LoadError
            error={published.error}
            messageKey={
              shouldRetry(0, published.error)
                ? "publication.live.error"
                : "publication.live.notFound"
            }
            onRetry={() => void published.refetch()}
          />
        </KeepFocus>
      )}
      {underWay !== null && (
        <p className="pub-latest">
          <StateBadge state={underWay.state} />
          <Link
            to="/documents/$documentId/publication"
            params={{ documentId }}
            search={{ request: underWay.id }}
          >
            {t("publication.actions.open")}
          </Link>
        </p>
      )}
    </div>
  );
}
