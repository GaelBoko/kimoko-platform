// Entry of the document screen towards its publication (E10.5a): the latest request and its
// state, or the way to prepare one. Never the primary action of the document screen.
import { buttonVariants } from "@kimoko/ui";
import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { FINISHED } from "./constants";
import { useLatestRequest } from "./queries";
import { StateBadge } from "./StateBadge";

export function LatestRequest({ documentId }: { documentId: string }) {
  const { t } = useTranslation();
  const latest = useLatestRequest(documentId);
  // While read, the line holds the place of a state and its link, laid out as they will be (one
  // line, or two under 40rem): the screen does not move when they come (CLS).
  if (latest.isPending) {
    return (
      <p className="pub-latest" aria-hidden="true">
        <span className="pub-state pub-ghost">{" "}</span>
        <span className="pub-ghost pub-ghost-link" />
      </p>
    );
  }
  const request = latest.data ?? null;
  // An unreadable list still leaves the way to the screen, which says what goes wrong.
  if (request === null || FINISHED.includes(request.state)) {
    return (
      <p className="pub-latest">
        {request === null && latest.isSuccess && (
          <span className="muted">
            {t("publication.empty.noRequest")} {t("publication.empty.noRequestHelp")}
          </span>
        )}
        <Link
          to="/documents/$documentId/publication"
          params={{ documentId }}
          search={{}}
          className={buttonVariants({ variant: "outline" })}
        >
          {t("publication.actions.prepare")}
        </Link>
      </p>
    );
  }
  return (
    <p className="pub-latest">
      <StateBadge state={request.state} />
      <Link
        to="/documents/$documentId/publication"
        params={{ documentId }}
        search={{ request: request.id }}
      >
        {t("publication.actions.open")}
      </Link>
    </p>
  );
}
