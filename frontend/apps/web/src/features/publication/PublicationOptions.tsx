// Change the options of a publication (E12.5d, ADR 0085): the button, and the form that takes the
// place of what the section says. Only what changed is sent: an end date left alone keeps its
// hour, and may be past. The API takes no `Idempotency-Key` here: `If-Match` protects the `PATCH`.
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, type RefObject, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { useSession } from "../session/SessionProvider";
import { fieldError, refusal } from "./errors";
import { KeepFocus, secondFactorButton } from "./KeepFocus";
import { refusalOf } from "./lifecycle";
import { expiresToIso, isoToDay } from "./mutations";
import { DownloadField, ExpiresField } from "./OptionsSection";
import { isActive, type Outcome, type usePortal } from "./portal";
import {
  type Publication,
  type PublicationVersion,
  requestKey,
  type RequestVersion,
  useRereadPublication,
} from "./queries";
import { fromRequest } from "./scope";

type Body = components["schemas"]["PublicationUpdateIn"];
type Field = keyof Body;

interface Draft {
  /** What the choices are made on: its `ETag` goes with them. */
  base: PublicationVersion;
  download: string;
  /** `AAAA-MM-JJ`, or "" for no end. */
  expires: string;
  future: boolean;
  touched: boolean;
}

const draftOf = (base: PublicationVersion): Draft => ({
  base,
  download: base.record.download_terms,
  expires: isoToDay(base.record.expires_at),
  future: base.record.include_future_pages,
  touched: false,
});

/** The fields that changed, and those (`unsure`) already sent without an answer. */
function bodyOf(draft: Draft, unsure: ReadonlySet<Field>): Body {
  const { record } = draft.base;
  const sameDay = draft.expires === isoToDay(record.expires_at);
  const all: Required<Body> = {
    expires_at: sameDay ? record.expires_at : expiresToIso(draft.expires),
    download_terms: draft.download as NonNullable<Body["download_terms"]>,
    include_future_pages: draft.future,
  };
  const wanted = (field: Field) => unsure.has(field) || all[field] !== record[field];
  return Object.fromEntries(Object.entries(all).filter(([field]) => wanted(field as Field)));
}

const time = (iso: string | null) => (iso === null ? null : new Date(iso).getTime());

/** Does the publication already have everything that was sent? */
const has = (record: Publication, body: Body) =>
  (Object.keys(body) as Field[]).every((field) =>
    field === "expires_at"
      ? time(record.expires_at) === time(body.expires_at ?? null)
      : record[field] === body[field],
  );

const isLost = (error: unknown) => !(error instanceof ApiError) || error.status >= 500;

/** Where a refusal is said: the version (412) and the date (422) are proper to the options. */
function optionsRefusal(error: unknown) {
  const field = fieldError(error);
  if (field?.field === "expires_at") return { where: "field" as const, key: field.key };
  if (error instanceof ApiError && error.status === 412) {
    return { where: "conflict" as const, key: "publication.live.options.conflict" };
  }
  return refusalOf(error);
}

export function usePublicationOptions({
  documentId,
  record,
  portal,
  online,
  offlineId,
  headingRef,
  refusedRef,
  onOutcome,
}: {
  documentId: string;
  /** The publication as the section shows it; undefined when nothing of it may be shown. */
  record: Publication | undefined;
  portal: ReturnType<typeof usePortal>;
  online: boolean;
  /** What explains the inactive button without the network. */
  offlineId: string;
  headingRef: RefObject<HTMLElement>;
  /** What the section says of a refusal: takes the focus with it. */
  refusedRef: RefObject<HTMLElement>;
  onOutcome: (outcome: Outcome | null) => void;
}): { button: ReactNode; form: ReactNode } {
  const { t } = useTranslation();
  const id = useId();
  const { api, activeOrganizationId: org } = useSession();
  const queryClient = useQueryClient();
  const readAgain = useRereadPublication(documentId);
  const { detail, request } = portal;
  const [draft, setDraft] = useState<Draft | null>(null);
  // Sent without an answer: they may have been saved.
  const unsure = useRef(new Set<Field>());
  // A second click comes before `isPending` is drawn.
  const sending = useRef(false);
  const openerRef = useRef<HTMLButtonElement>(null);
  const firstRef = useRef<HTMLSelectElement>(null);
  const expiresRef = useRef<HTMLInputElement>(null);
  const alertRef = useRef<HTMLDivElement>(null);
  const saveRef = useRef<HTMLButtonElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const afterClose = useRef<"opener" | "heading" | "refused">("opener");

  const close = (to: typeof afterClose.current) => {
    afterClose.current = to;
    setDraft(null);
  };

  const read = async (publicationId: string) => {
    const { data, error, response } = await api.GET("/api/v1/publications/{publication_id}", {
      params: { path: { publication_id: publicationId } },
    });
    if (data === undefined) throw refusal(response.status, error);
    return { record: data, etag: response.headers.get("ETag") ?? "" };
  };

  const send = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async ({ base, body }: { base: PublicationVersion; body: Body }) => {
      const { data, error, response } = await api.PATCH("/api/v1/publications/{publication_id}", {
        params: { path: { publication_id: base.record.id }, header: { "If-Match": base.etag } },
        body,
      });
      if (data !== undefined) {
        return { record: data, etag: response.headers.get("ETag") ?? "" };
      }
      if (response.status === 412 && unsure.current.size > 0) {
        // Perhaps our own sending, whose answer was lost: then it is done, not in conflict.
        const now = await read(base.record.id);
        if (isActive(now.record) && has(now.record, body)) return now;
      }
      throw refusal(response.status, error);
    },
    onSuccess: (version) => {
      const { id: publicationId, request_id, state, ...options } = version.record;
      queryClient.setQueryData<PublicationVersion>(["publication", org, publicationId], version);
      queryClient.setQueryData<RequestVersion>(requestKey(org, request_id), (known) => {
        if (known === undefined) return known;
        const { expires_at, download_terms, include_future_pages } = options;
        const changed = { expires_at, download_terms, include_future_pages };
        return { ...known, record: { ...known.record, ...changed } };
      });
      onOutcome({ id: publicationId, what: "done", action: "options", state, at: Date.now() });
      close("heading");
      readAgain(request_id);
    },
    onError: (error, { base, body }) => {
      if (isLost(error)) for (const field of Object.keys(body)) unsure.current.add(field as Field);
      const { where, what } = { what: undefined, ...optionsRefusal(error) };
      if (where === "mfa") secondFactorButton()?.focus();
      if (where === "field") expiresRef.current?.focus();
      if (where !== "section" || what === undefined) return;
      onOutcome({ id: base.record.id, what, at: Date.now() });
      close("refused");
      readAgain(base.record.request_id);
    },
    onSettled: () => {
      sending.current = false;
    },
  });
  const failure = send.isError ? optionsRefusal(send.error) : null;
  const said = failure !== null && ["dialog", "conflict"].includes(failure.where) ? failure : null;
  const alerted = said !== null;

  // Read again meanwhile: untouched, the form follows; with choices made, it keeps the version
  // they were made on, and the API answers 412.
  const now = detail.data;
  if (
    draft !== null &&
    !draft.touched &&
    now?.record.id === draft.base.record.id &&
    now.etag !== draft.base.etag
  ) {
    setDraft(draftOf(now));
  }

  // Ended elsewhere, or the right lost: the form goes, and what was not done is said.
  const over =
    draft !== null && (record?.id !== draft.base.record.id || record.can.update === false);
  const leave = () => {
    if (record !== undefined && !isActive(record)) {
      onOutcome({ id: record.id, what: "changed", at: detail.dataUpdatedAt });
      readAgain(record.request_id);
      close("refused");
    } else if (record !== undefined && draft?.touched === true) {
      onOutcome({ id: record.id, what: "forbidden", at: detail.dataUpdatedAt });
      close("refused");
    } else close("opener");
  };
  const leaveRef = useRef(leave);
  leaveRef.current = leave;
  useEffect(() => {
    if (over) leaveRef.current();
  }, [over]);

  const open = draft !== null;
  const wasOpen = useRef(false);
  useEffect(() => {
    if (open) firstRef.current?.focus();
    else if (wasOpen.current) {
      const to = { opener: openerRef, heading: headingRef, refused: refusedRef };
      (to[afterClose.current].current ?? headingRef.current)?.focus();
    }
    wasOpen.current = open;
  }, [open, headingRef, refusedRef]);
  useEffect(() => {
    // Each refusal, not each drawing of it.
    if (alerted) alertRef.current?.focus();
  }, [alerted, send.error]);

  const start = (version: PublicationVersion) => {
    send.reset();
    unsure.current.clear();
    setDraft(draftOf(version));
  };
  const cancel = () => {
    if (draft === null || send.isPending) return;
    // Given up after an error: the options may have been saved, the answer lost.
    if (send.isError || unsure.current.size > 0) readAgain(draft.base.record.request_id);
    close("opener");
  };
  const save = () => {
    if (draft === null || !online || !navigator.onLine || sending.current) return;
    const body = bodyOf(draft, unsure.current);
    // Nothing to change: the API refuses an empty body.
    if (Object.keys(body).length === 0) return cancel();
    sending.current = true;
    send.mutate({ base: draft.base, body });
  };
  const reload = async () => {
    if (!online || !navigator.onLine) return;
    const fresh = await detail.refetch();
    // Given up meanwhile.
    if (!wasOpen.current) return;
    // Not read: the section says it, the choices stay.
    if (!fresh.isSuccess || !fresh.data.record.can.update) return;
    start(fresh.data);
    readAgain(fresh.data.record.request_id);
    firstRef.current?.focus();
  };
  const change = (patch: Partial<Draft>) => {
    // Sent as it is now: not changed meanwhile.
    if (send.isPending) return;
    setDraft((current) => current && { ...current, ...patch, touched: true });
    // A conflict lasts until the publication is read again.
    if (send.isError && failure?.where !== "conflict") send.reset();
  };

  const button =
    record?.can.update === true && now !== undefined && now.etag !== "" ? (
      <KeepFocus to={headingRef}>
        <Button
          ref={openerRef}
          aria-disabled={!online}
          aria-describedby={online ? undefined : offlineId}
          onClick={() => {
            if (!online) return;
            onOutcome(null);
            start(now);
          }}
        >
          {t("publication.live.options.action")}
        </Button>
      </KeepFocus>
    ) : null;
  if (draft === null || over) return { button, form: null };

  const formOfflineId = `${id}-offline`;
  const inactive = {
    "aria-disabled": !online || send.isPending,
    "aria-describedby": online ? undefined : formOfflineId,
  };
  // Pages archived later never go with a selection; not offered while the scope is unknown.
  const takesFuture = request !== undefined && fromRequest(request).mode === "all";
  const form = (
    <KeepFocus to={headingRef}>
      {said !== null && (
        <KeepFocus to={saveRef}>
          <div role="alert" tabIndex={-1} ref={alertRef} className="pub-alert">
            <p>{t(said.key)}</p>
            {said.where === "conflict" && (
              <Button {...inactive} onClick={() => void reload()}>
                {t("publication.live.options.reload")}
              </Button>
            )}
            {said.where === "dialog" && isLost(send.error) && (
              // Through the form: a date not finished stops it, as with « Enregistrer ».
              <Button {...inactive} onClick={() => formRef.current?.requestSubmit()}>
                {t("session.retry")}
              </Button>
            )}
          </div>
        </KeepFocus>
      )}
      <form
        ref={formRef}
        aria-label={t("publication.live.options.form")}
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <DownloadField
          id={`${id}-download`}
          value={draft.download}
          fieldRef={firstRef}
          onChange={(download) => change({ download })}
        />
        <ExpiresField
          id={`${id}-expires_at`}
          value={draft.expires}
          error={failure?.where === "field" ? t(failure.key) : null}
          fieldRef={expiresRef}
          onChange={(expires) => change({ expires })}
        />
        {takesFuture && (
          <>
            <label className="pub-check">
              <input
                type="checkbox"
                checked={draft.future}
                aria-describedby={`${id}-future`}
                onChange={(event) => change({ future: event.target.checked })}
              />
              {t("publication.scope.future")}
            </label>
            <p id={`${id}-future`} className="muted">
              {t("publication.live.options.futureHelp")}
            </p>
          </>
        )}
        <p className="pub-note">{t("publication.live.options.note")}</p>
        {!online && (
          <p id={formOfflineId} className="import-offline">
            {t("publication.live.options.offline")}
          </p>
        )}
        <p className="pub-actions">
          <Button ref={saveRef} type="submit" variant="primary" {...inactive}>
            {t("publication.live.options.save")}
          </Button>
          <Button aria-disabled={send.isPending} onClick={cancel}>
            {t("publication.live.options.cancel")}
          </Button>
        </p>
      </form>
    </KeepFocus>
  );
  return { button, form };
}
