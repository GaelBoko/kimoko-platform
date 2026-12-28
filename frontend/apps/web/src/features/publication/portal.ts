// The publication of a document as the portal has it (E12.5a): which one to show, its pages in
// words, and everything the section "Sur le portail" waits for.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { FINISHED } from "./constants";
import {
  type Publication,
  publicationsKey,
  type PublicationSummary,
  usePublicationDetail,
  usePublicationEvent,
  usePublicationOf,
  useRequest,
} from "./queries";
import { useSession } from "../session/SessionProvider";

const ACTIVE = ["published", "suspended"];
/** States a request shares with its publication. */
const ON_PORTAL = [...ACTIVE, "withdrawn", "expired"];

export const isActive = (publication: Pick<PublicationSummary, "state">) =>
  ACTIVE.includes(publication.state);

/** The latest request, when it is under way and is not the one of the publication shown. */
export function requestUnderWay<R extends { id: string; state: string }>(
  latest: R | null | undefined,
  publication: Pick<PublicationSummary, "request_id"> | null,
): R | null {
  if (latest == null || FINISHED.includes(latest.state)) return null;
  return latest.id === publication?.request_id ? null : latest;
}

/** Numbers of the pages on the portal, as runs: `[[1, 4], [6, 13]]`; two in a row stay apart. */
export function pageRuns(pages: Publication["pages"]): [number, number][] {
  const runs: [number, number][] = [];
  const numbers = pages.filter((page) => page.withdrawn_at === null).map((page) => page.number);
  for (const number of numbers.sort((a, b) => a - b)) {
    const last = runs.at(-1);
    if (last !== undefined && number === last[1] + 1) last[1] = number;
    else runs.push([number, number]);
  }
  return runs.flatMap(([from, to]): [number, number][] =>
    to === from + 1
      ? [
          [from, from],
          [to, to],
        ]
      : [[from, to]],
  );
}

/** The publication to show and its reads, each at most once and only when it serves. */
export function usePortal(documentId: string, isAuthor: boolean) {
  const list = usePublicationOf(documentId);
  const summary = list.data ?? null;
  const detail = usePublicationDetail(summary?.id);
  const publication = detail.data?.record;
  const event = usePublicationEvent(summary?.id, publication?.state ?? summary?.state);
  // Who may read the request is the author, or who may change the publication (`can.update`).
  const readsRequest =
    summary !== null && isActive(summary) && (isAuthor || publication?.can.update === true);
  const requestId = readsRequest ? summary.request_id : undefined;
  const request = useRequest(requestId, false);
  const waits = [
    list,
    ...(summary === null ? [] : [detail]),
    ...(event.wanted ? [event.query] : []),
    ...(requestId === undefined ? [] : [request]),
  ].filter((query) => query.isPending);
  return {
    list,
    summary,
    detail,
    event: event.query,
    /** The request of an active publication, for who may read it. */
    requestId,
    request: request.data?.record,
    /** Nothing left to wait for, or no network to wait on: the section is drawn once. */
    ready: waits.every((query) => query.fetchStatus === "paused"),
  };
}

/** A request that reaches (or leaves) the portal while shown: its publication is read again. */
export function useFollowRequest(
  documentId: string,
  request: { id: string; state: string } | undefined,
  shown: PublicationSummary | null,
) {
  const { activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const behind =
    request !== undefined &&
    ON_PORTAL.includes(request.state) &&
    (shown?.request_id !== request.id || shown.state !== request.state);
  useEffect(() => {
    if (behind) {
      const org = activeOrganizationId;
      void queryClient.invalidateQueries({ queryKey: publicationsKey(org, documentId) });
      void queryClient.invalidateQueries({ queryKey: ["publication", org] });
    }
  }, [behind, queryClient, activeOrganizationId, documentId]);
}
