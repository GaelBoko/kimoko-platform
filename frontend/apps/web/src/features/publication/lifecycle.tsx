// Withdraw (E12.5b, ADR 0083), suspend and resume (E12.5c, ADR 0084) a publication: the buttons,
// their dialog, and what the section says afterwards. The API alone says who may (`can`). The
// reason lives in the dialog and in the body of the request, nowhere else.
import { Button } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, type RefObject, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { PublicationError, refusal } from "./errors";
import { KeepFocus, secondFactorButton } from "./KeepFocus";
import type { Action, Outcome } from "./portal";
import {
  latestKey,
  type Publication,
  publicationsKey,
  type PublicationSummary,
  requestKey,
  type RequestVersion,
} from "./queries";
import { ReasonDialog } from "./ReasonDialog";

/** In the order of their buttons. */
const ACTIONS: Action[] = ["resume", "suspend", "withdraw"];
/** What the dialog says of each. */
const EFFECTS: Record<Action, string[]> = {
  resume: ["copy", "checks", "future"],
  suspend: ["copy", "hidden", "later"],
  withdraw: ["copy", "final", "pages", "seen"],
};

interface Sent {
  action: Action;
  publication: Publication;
  /** Empty for a resumption, which has none. */
  reason: string;
}

/** One `Idempotency-Key` per sending: kept when the answer is lost, renewed by any other. */
function useSend(documentId: string, onOutcome: (outcome: Outcome) => void) {
  const { api, activeOrganizationId: org } = useSession();
  const queryClient = useQueryClient();
  const key = useRef(newIdempotencyKey());
  const renew = () => {
    key.current = newIdempotencyKey();
  };
  // Forgotten, not only read again: the reason of a past suspension is not the one in force.
  const forgetReason = (id: string) =>
    queryClient.removeQueries({ queryKey: ["publication-event", org, id] });
  // Not awaited: the dialog does not wait for reads that the network may hold.
  const readAgain = (requestId: string) => {
    for (const queryKey of [
      publicationsKey(org, documentId),
      ["publication", org],
      requestKey(org, requestId),
      latestKey(org, documentId),
    ]) {
      void queryClient.invalidateQueries({ queryKey });
    }
  };
  const send = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async ({ action, publication, reason }: Sent) => {
      const params = {
        path: { publication_id: publication.id },
        header: { [IDEMPOTENCY_HEADER]: key.current },
      };
      const { data, error, response } =
        action === "resume"
          ? await api.POST("/api/v1/publications/{publication_id}/resume", { params })
          : await api.POST(`/api/v1/publications/{publication_id}/${action}`, {
              params,
              body: { reason },
            });
      if (data === undefined && response.status >= 500) throw refusal(response.status, error);
      renew();
      if (data === undefined) throw refusal(response.status, error);
      return data;
    },
    onSuccess: ({ id, request_id, state, ended_at }, { action }) => {
      onOutcome({ id, what: "done", action, state, at: Date.now() });
      // Shown at once from the answer, whatever becomes of the reads that follow. Its address on
      // the portal and what may be done next come from them only.
      const over = { state, ended_at, public_url: null };
      queryClient.setQueryData<PublicationSummary | null>(
        publicationsKey(org, documentId),
        (known) => (known?.id === id ? { ...known, ...over } : known),
      );
      queryClient.setQueryData<{ record: Publication; etag: string }>(
        ["publication", org, id],
        (known) => {
          if (known === undefined) return known;
          // Options change in both active states: the request stays readable meanwhile.
          const update = action !== "withdraw" && known.record.can.update;
          const can = { update, withdraw: false, suspend: false, resume: false };
          return { ...known, record: { ...known.record, ...over, can } };
        },
      );
      queryClient.setQueryData<RequestVersion>(
        requestKey(org, request_id),
        (known) => known && { ...known, record: { ...known.record, state } },
      );
      forgetReason(id);
      readAgain(request_id);
    },
    onError: (error, { publication }) => {
      const { where, what } = refusalOf(error);
      if (where !== "section" || what === undefined) return;
      onOutcome({ id: publication.id, what, at: Date.now() });
      forgetReason(publication.id);
      readAgain(publication.request_id);
    },
  });
  return { send, renew, readAgain };
}

/** Where a refusal is said, and how. */
function refusalOf(error: unknown): {
  where: "field" | "dialog" | "section" | "mfa";
  key: string;
  retry?: boolean;
  what?: "changed" | "gone";
} {
  if (!(error instanceof ApiError) || error.status >= 500) {
    return { where: "dialog", key: "publication.error.action", retry: true };
  }
  if (error.code === "MFA_REQUIRED") return { where: "mfa", key: "" };
  if (error.code === "PUBLICATION_INVALID_TRANSITION") {
    return { where: "section", key: "", what: "changed" };
  }
  if (error instanceof PublicationError && error.status === 422 && error.field === "reason") {
    return { where: "field", key: "publication.live.reasonLength" };
  }
  // Gone, or the right to it is.
  if (error.status === 404) return { where: "section", key: "", what: "gone" };
  if (error.status === 403) {
    return { where: "dialog", key: "publication.live.forbidden" };
  }
  return { where: "dialog", key: "publication.error.unexpected" };
}

export function useLifecycle({
  documentId,
  record,
  online,
  primary,
  offlineId,
  headingRef,
  refusedRef,
  onOutcome,
}: {
  documentId: string;
  record: Publication | undefined;
  online: boolean;
  /** Resuming is the primary action of a suspended publication. */
  primary: boolean;
  /** What explains the inactive buttons without the network. */
  offlineId: string;
  /** Takes the focus once done: the button is gone. */
  headingRef: RefObject<HTMLElement>;
  /** What the section says of a refusal: takes the focus with it. */
  refusedRef: RefObject<HTMLElement>;
  /** What the section is to say; null when a new action starts. */
  onOutcome: (outcome: Outcome | null) => void;
}): { buttons: ReactNode[]; dialog: ReactNode } {
  const { t } = useTranslation();
  const { send, renew, readAgain } = useSend(documentId, onOutcome);
  const [open, setOpen] = useState(false);
  // Kept while the dialog closes.
  const [action, setAction] = useState<Action>("withdraw");
  const asksReason = action !== "resume";
  // Each opening mounts the dialog afresh: an empty reason.
  const [openings, setOpenings] = useState(0);
  // One sending at a time, whatever the action; a second click comes before `isPending` is drawn.
  const sending = useRef(false);
  const openerRef = useRef<HTMLButtonElement | null>(null);
  const reasonRef = useRef<HTMLTextAreaElement>(null);
  const afterClose = useRef<"opener" | "heading" | "refused" | "mfa">("opener");

  const failure = send.isError ? refusalOf(send.error) : null;
  const close = (to: typeof afterClose.current) => {
    afterClose.current = to;
    setOpen(false);
  };
  const confirm = (reason: string) => {
    if (record === undefined || !navigator.onLine || sending.current) return;
    sending.current = true;
    send.mutate(
      { action, publication: record, reason },
      {
        onSuccess: () => close("heading"),
        onError: (error) => {
          const { where } = refusalOf(error);
          if (where === "field") reasonRef.current?.focus();
          if (where === "mfa") close("mfa");
          if (where === "section") close("refused");
        },
        onSettled: () => {
          sending.current = false;
        },
      },
    );
  };

  return {
    buttons: ACTIONS.filter((offered) => record?.can[offered] === true).map((offered) => (
      <KeepFocus key={offered} to={headingRef}>
        <Button
          variant={offered === "resume" && primary ? "primary" : "outline"}
          aria-disabled={!online}
          aria-describedby={online ? undefined : offlineId}
          onClick={(event) => {
            if (!online) return;
            openerRef.current = event.currentTarget;
            send.reset();
            renew();
            onOutcome(null);
            setAction(offered);
            setOpenings((n) => n + 1);
            setOpen(true);
          }}
        >
          {t(`publication.live.${offered}.action`)}
        </Button>
      </KeepFocus>
    )),
    dialog: (
      <ReasonDialog
        key={openings}
        open={open}
        texts={{
          title: t(`publication.live.${action}.title`),
          body: (
            <ul className="pub-consequences">
              {EFFECTS[action].map((effect) => (
                <li key={effect}>{t(`publication.live.${action}.effects.${effect}`)}</li>
              ))}
            </ul>
          ),
          ...(asksReason && {
            reason: {
              label: t("publication.live.reason"),
              help: t(`publication.live.${action}.help`),
              length: t("publication.live.reasonLength"),
            },
          }),
          submit: t(`publication.live.${action}.action`),
          offline: t(`publication.live.${action}.offline`),
        }}
        fieldError={failure?.where === "field" ? failure.key : null}
        error={
          failure?.where === "dialog"
            ? {
                // Nothing was typed for a resumption: nothing to call kept.
                key: failure.retry && !asksReason ? "publication.live.resume.error" : failure.key,
                retry: failure.retry === true,
              }
            : null
        }
        pending={send.isPending}
        offline={!online}
        reasonRef={reasonRef}
        returnFocus={() => {
          const target = {
            opener: openerRef.current?.isConnected ? openerRef.current : null,
            heading: headingRef.current,
            refused: refusedRef.current,
            mfa: secondFactorButton(),
          }[afterClose.current];
          // The opener may be gone: done elsewhere, or the right lost.
          (target ?? headingRef.current)?.focus();
        }}
        onReasonChange={() => {
          renew();
          if (send.isError) send.reset();
        }}
        onClose={() => {
          // Given up after an error: the action may have been done, its answer lost.
          if (send.isError && record !== undefined) readAgain(record.request_id);
          close("opener");
        }}
        onConfirm={confirm}
      />
    ),
  };
}
