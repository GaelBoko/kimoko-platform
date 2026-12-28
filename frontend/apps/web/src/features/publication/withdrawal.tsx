// "Retirer la publication" (E12.5b, ADR 0083): the button, its dialog, and what the section says
// afterwards. The API alone says who may (`can.withdraw`). The reason lives in the dialog and in
// the body of the request, nowhere else.
import { Button } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, type RefObject, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { PublicationError, refusal } from "./errors";
import { secondFactorButton } from "./KeepFocus";
import type { Outcome } from "./portal";
import {
  latestKey,
  type Publication,
  publicationsKey,
  type PublicationSummary,
  requestKey,
  type RequestVersion,
} from "./queries";
import { ReasonDialog } from "./ReasonDialog";

/** One `Idempotency-Key` per reason: kept when the answer is lost, renewed by any other. */
function useWithdraw(documentId: string, onOutcome: (outcome: Outcome) => void) {
  const { api, activeOrganizationId: org } = useSession();
  const queryClient = useQueryClient();
  const key = useRef(newIdempotencyKey());
  const renew = () => {
    key.current = newIdempotencyKey();
  };
  // Not awaited: the dialog does not wait for reads that the network may hold.
  const readAgain = (requestId: string) => {
    for (const queryKey of [
      publicationsKey(org, documentId),
      ["publication", org],
      ["publication-event", org],
      requestKey(org, requestId),
      latestKey(org, documentId),
    ]) {
      void queryClient.invalidateQueries({ queryKey });
    }
  };
  const withdraw = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async ({ publication, reason }: { publication: Publication; reason: string }) => {
      const { data, error, response } = await api.POST(
        "/api/v1/publications/{publication_id}/withdraw",
        {
          params: {
            path: { publication_id: publication.id },
            header: { [IDEMPOTENCY_HEADER]: key.current },
          },
          body: { reason },
        },
      );
      if (data === undefined && response.status >= 500) throw refusal(response.status, error);
      renew();
      if (data === undefined) throw refusal(response.status, error);
      return data;
    },
    onSuccess: ({ id, request_id, state, ended_at }) => {
      onOutcome({ id, what: "done", at: Date.now() });
      // Shown at once from the answer, whatever becomes of the reads that follow.
      const over = { state, ended_at, public_url: null };
      queryClient.setQueryData<PublicationSummary | null>(
        publicationsKey(org, documentId),
        (known) => (known?.id === id ? { ...known, ...over } : known),
      );
      queryClient.setQueryData<{ record: Publication; etag: string }>(
        ["publication", org, id],
        (known) => {
          if (known === undefined) return known;
          const can = { update: false, withdraw: false, suspend: false, resume: false };
          return { ...known, record: { ...known.record, ...over, can } };
        },
      );
      queryClient.setQueryData<RequestVersion>(
        requestKey(org, request_id),
        (known) => known && { ...known, record: { ...known.record, state } },
      );
      readAgain(request_id);
    },
    onError: (error, { publication }) => {
      const { where, what } = refusalOf(error);
      if (where !== "section" || what === undefined) return;
      onOutcome({ id: publication.id, what, at: Date.now() });
      readAgain(publication.request_id);
    },
  });
  return { withdraw, renew };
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
    return { where: "dialog", key: "publication.live.notFound" };
  }
  return { where: "dialog", key: "publication.error.unexpected" };
}

export function useWithdrawal({
  documentId,
  record,
  online,
  offlineId,
  headingRef,
  refusedRef,
  onOutcome,
}: {
  documentId: string;
  record: Publication | undefined;
  online: boolean;
  /** What explains the inactive button without the network. */
  offlineId: string;
  /** Takes the focus once withdrawn: the button is gone. */
  headingRef: RefObject<HTMLElement>;
  /** What the section says of a refusal: takes the focus with it. */
  refusedRef: RefObject<HTMLElement>;
  /** What the section is to say; null when a new withdrawal starts. */
  onOutcome: (outcome: Outcome | null) => void;
}): { button: ReactNode; dialog: ReactNode } {
  const { t } = useTranslation();
  const { withdraw, renew } = useWithdraw(documentId, onOutcome);
  const [open, setOpen] = useState(false);
  // Each opening mounts the dialog afresh: an empty reason.
  const [openings, setOpenings] = useState(0);
  // A second click comes before `isPending` is drawn.
  const sending = useRef(false);
  const openerRef = useRef<HTMLButtonElement>(null);
  const reasonRef = useRef<HTMLTextAreaElement>(null);
  const afterClose = useRef<"opener" | "heading" | "refused" | "mfa">("opener");

  const failure = withdraw.isError ? refusalOf(withdraw.error) : null;
  const close = (to: typeof afterClose.current) => {
    afterClose.current = to;
    setOpen(false);
  };
  const send = (reason: string) => {
    if (record === undefined || !navigator.onLine || sending.current) return;
    sending.current = true;
    withdraw.mutate(
      { publication: record, reason },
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
    button: record?.can.withdraw === true && (
      <Button
        ref={openerRef}
        aria-disabled={!online}
        aria-describedby={online ? undefined : offlineId}
        onClick={() => {
          if (!online) return;
          withdraw.reset();
          renew();
          onOutcome(null);
          setOpenings((n) => n + 1);
          setOpen(true);
        }}
      >
        {t("publication.live.withdraw.action")}
      </Button>
    ),
    dialog: (
      <ReasonDialog
        key={openings}
        open={open}
        texts={{
          title: t("publication.live.withdraw.title"),
          body: (
            <ul className="pub-consequences">
              {["copy", "final", "pages", "seen"].map((effect) => (
                <li key={effect}>{t(`publication.live.withdraw.effects.${effect}`)}</li>
              ))}
            </ul>
          ),
          label: t("publication.live.reason"),
          help: t("publication.live.withdraw.help"),
          submit: t("publication.live.withdraw.action"),
          length: t("publication.live.reasonLength"),
          offline: t("publication.live.withdraw.offline"),
        }}
        fieldError={failure?.where === "field" ? failure.key : null}
        error={
          failure?.where === "dialog" ? { key: failure.key, retry: failure.retry === true } : null
        }
        pending={withdraw.isPending}
        offline={!online}
        reasonRef={reasonRef}
        returnFocus={() => {
          const target = {
            opener: openerRef.current,
            heading: headingRef.current,
            refused: refusedRef.current,
            mfa: secondFactorButton(),
          }[afterClose.current];
          // The opener may be gone: withdrawn elsewhere, or the right lost.
          (target ?? headingRef.current)?.focus();
        }}
        onReasonChange={() => {
          renew();
          if (withdraw.isError) withdraw.reset();
        }}
        onClose={() => close("opener")}
        onConfirm={send}
      />
    ),
  };
}
