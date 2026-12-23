// Writes of the publication screen: save (create or PATCH), submit then authorize, cancel, run
// the checks again, lift a doubt (E10.5b).
// Each gesture has its own `Idempotency-Key`, kept for "Réessayer" and renewed after a success
// (E2.5b); no automatic retry (`If-Match`, frontend/CLAUDE.md). Never queued while offline
// (`networkMode: "always"`): a write without the network fails at once and is not sent again
// when the network comes back (CLAUDE.md §10.1); the screen does not even start it offline.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";

import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { DECLARATION_VERSION } from "./constants";
import { refusal, PublicationError } from "./errors";
import { latestKey, requestKey, type RequestRecord, type RequestVersion } from "./queries";
import { emptyScope, fromRequest, includesFuture, type ScopeDraft, toScope } from "./scope";

export interface RequestForm {
  scope: ScopeDraft;
  publicTitle: string;
  description: string;
  /** "" while none is chosen. */
  license: string;
  download: string;
  /** `AAAA-MM-JJ`, or "" for no end. */
  expires: string;
}

export const blankForm: RequestForm = {
  scope: emptyScope,
  publicTitle: "",
  description: "",
  // Hypothesis (notes.md §3, question 2): no licence by default, the author chooses one.
  license: "",
  download: "view_only",
  expires: "",
};

const pad = (n: number) => String(n).padStart(2, "0");

/** The end date chosen, as the start of that day where the author is. */
export function expiresToIso(day: string): string | null {
  const [y, m, d] = day.split("-").map(Number);
  if (day === "" || y === undefined || m === undefined || d === undefined) return null;
  return new Date(y, m - 1, d).toISOString();
}

export function isoToDay(iso: string | null): string {
  if (iso === null) return "";
  const date = new Date(iso);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function formOf(record: RequestRecord): RequestForm {
  return {
    scope: fromRequest(record),
    publicTitle: record.public_title,
    description: record.public_description ?? "",
    license: record.license ?? "",
    download: record.download_terms,
    expires: isoToDay(record.expires_at),
  };
}

/** Fields of a create or a `PATCH`: every one is sent, `null` clears (API §9.6). */
export function bodyOf(form: RequestForm) {
  return {
    scope: toScope(form.scope),
    include_future_pages: includesFuture(form.scope),
    public_title: form.publicTitle.trim(),
    public_description: form.description.trim() === "" ? null : form.description.trim(),
    license: form.license === "" ? null : form.license,
    download_terms: form.download,
    expires_at: expiresToIso(form.expires),
  };
}

interface Step {
  version: RequestVersion | undefined;
  form: RequestForm;
}

export function usePublicationActions(
  documentId: string,
  onSaved: (version: RequestVersion) => void,
) {
  const { api, activeOrganizationId: org } = useSession();
  const queryClient = useQueryClient();
  const keys = useRef({
    create: newIdempotencyKey(),
    submit: newIdempotencyKey(),
    authorize: newIdempotencyKey(),
    cancel: newIdempotencyKey(),
    recheck: newIdempotencyKey(),
    override: newIdempotencyKey(),
  });
  const renew = (gesture: keyof typeof keys.current) => {
    keys.current[gesture] = newIdempotencyKey();
  };

  /** A refusal ends the gesture (a 4xx does not change by retrying); a lost answer keeps it. */
  const refuse = (gesture: keyof typeof keys.current, response: Response, error: unknown) => {
    if (response.status < 500) renew(gesture);
    return refusal(response.status, error);
  };

  /** Every answer that carries the request is kept: a later step may still fail. */
  const keep = (
    gesture: keyof typeof keys.current,
    record: RequestRecord | undefined,
    response: Response,
    error: unknown,
  ) => {
    if (record === undefined) throw refuse(gesture, response, error);
    const version = { record, etag: response.headers.get("ETag") ?? "" };
    queryClient.setQueryData(requestKey(org, record.id), version);
    onSaved(version);
    return version;
  };

  const saveStep = async ({ version, form }: Step): Promise<RequestVersion> => {
    if (version === undefined) {
      const { data, error, response } = await api.POST("/api/v1/publication-requests", {
        params: { header: { [IDEMPOTENCY_HEADER]: keys.current.create } },
        body: { document_id: documentId, ...bodyOf(form) },
      });
      const saved = keep("create", data, response, error);
      renew("create");
      return saved;
    }
    const { data, error, response } = await api.PATCH("/api/v1/publication-requests/{request_id}", {
      params: { path: { request_id: version.record.id }, header: { "If-Match": version.etag } },
      body: bodyOf(form),
    });
    if (data === undefined) throw refusal(response.status, error);
    return keep("create", data, response, error);
  };

  const settled = async (error: unknown) => {
    // Another hand moved the request: show where it is now.
    if (error instanceof PublicationError && error.code === "PUBLICATION_INVALID_TRANSITION") {
      await queryClient.invalidateQueries({ queryKey: ["publication-request", org] });
    }
    await queryClient.invalidateQueries({ queryKey: latestKey(org, documentId) });
  };

  const save = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: saveStep,
    onSettled: (_data, error) => settled(error),
  });

  /** Save if needed, submit if still a draft, then authorize if the caller may (spec §A.3-4). */
  const authorize = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async ({ version, form, dirty }: Step & { dirty: boolean }) => {
      let current =
        version === undefined || (version.record.state === "draft" && dirty)
          ? await saveStep({ version, form })
          : version;
      if (current.record.state === "draft") {
        const { data, error, response } = await api.POST(
          "/api/v1/publication-requests/{request_id}/submit",
          {
            params: {
              path: { request_id: current.record.id },
              header: { [IDEMPOTENCY_HEADER]: keys.current.submit },
            },
          },
        );
        current = keep("submit", data, response, error);
        renew("submit");
      }
      if (!current.record.can.authorize) return false;
      const { data, error, response } = await api.POST(
        "/api/v1/publication-requests/{request_id}/authorize",
        {
          params: {
            path: { request_id: current.record.id },
            header: { [IDEMPOTENCY_HEADER]: keys.current.authorize },
          },
          body: { declaration_version: DECLARATION_VERSION, declaration_accepted: true },
        },
      );
      if (data === undefined) throw refuse("authorize", response, error);
      renew("authorize");
      await queryClient.invalidateQueries({ queryKey: requestKey(org, current.record.id) });
      return true;
    },
    onSettled: (_data, error) => settled(error),
  });

  const cancel = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async (requestId: string) => {
      const { data, error, response } = await api.POST(
        "/api/v1/publication-requests/{request_id}/cancel",
        {
          params: {
            path: { request_id: requestId },
            header: { [IDEMPOTENCY_HEADER]: keys.current.cancel },
          },
        },
      );
      const saved = keep("cancel", data, response, error);
      renew("cancel");
      return saved;
    },
    onSettled: (_data, error) => settled(error),
  });

  /** A refusal that says the results moved: they are read again; not one about a field. */
  const reread = async (error: unknown, requestId: string) => {
    if (
      error instanceof PublicationError &&
      error.field === null &&
      (error.status === 404 || error.status === 422 || error.code === "CHECK_NOT_OVERRIDABLE")
    ) {
      await queryClient.invalidateQueries({ queryKey: requestKey(org, requestId) });
    }
  };

  const recheck = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async (requestId: string) => {
      const { data, error, response } = await api.POST(
        "/api/v1/publication-requests/{request_id}/recheck",
        {
          params: {
            path: { request_id: requestId },
            header: { [IDEMPOTENCY_HEADER]: keys.current.recheck },
          },
        },
      );
      if (data === undefined) throw refuse("recheck", response, error);
      renew("recheck");
      await queryClient.invalidateQueries({ queryKey: requestKey(org, requestId) });
      return data;
    },
    onSettled: async (_data, error, requestId) => {
      await reread(error, requestId);
      await settled(error);
    },
  });

  const override = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async ({
      resultId,
      reason,
    }: {
      resultId: string;
      requestId: string;
      reason: string;
    }) => {
      const { data, error, response } = await api.POST(
        "/api/v1/publication-check-results/{result_id}/override",
        {
          params: {
            path: { result_id: resultId },
            header: { [IDEMPOTENCY_HEADER]: keys.current.override },
          },
          body: { reason },
        },
      );
      if (data === undefined) throw refuse("override", response, error);
      renew("override");
      return data;
    },
    onSettled: async (data, error, { requestId }) => {
      if (data !== undefined) {
        await queryClient.invalidateQueries({ queryKey: requestKey(org, requestId) });
      }
      await reread(error, requestId);
      await settled(error);
    },
  });

  /** Another body under the same key would be refused (`409 IDEMPOTENCY_KEY_REUSED`). */
  const formChanged = () => renew("create");
  /** Same for the reason of a lifting, and for a lifting of another result. */
  const reasonChanged = () => renew("override");

  return { save, authorize, cancel, recheck, override, formChanged, reasonChanged };
}
