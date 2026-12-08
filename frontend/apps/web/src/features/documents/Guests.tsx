// Invited contributors of a document (E4.6, H-08, H-36): only an active member of the
// organization, named by address. Shown to whom may invite (`can.invite`); the API decides.
import { Button } from "@kimoko/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { LoadError } from "../session/LoadError";
import { useSession } from "../session/SessionProvider";
import { documentErrorKey } from "./errors";

const FIELD_CODES = ["ALREADY_INVITED", "CANNOT_INVITE", "UNKNOWN_MEMBER"];

export function Guests({ documentId, sealed }: { documentId: string; sealed: boolean }) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const intent = useIdempotencyKey();
  const input = useRef<HTMLInputElement>(null);
  const [email, setEmail] = useState("");
  const [incomplete, setIncomplete] = useState(false);
  const queryKey = ["guests", activeOrganizationId, documentId];
  const guests = useQuery({
    queryKey,
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/documents/{document_id}/members", {
        params: { path: { document_id: documentId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey });

  const invite = useMutation({
    mutationFn: async () => {
      const { data, error, response } = await api.POST("/api/v1/documents/{document_id}/members", {
        params: { path: { document_id: documentId }, header: { [IDEMPOTENCY_HEADER]: intent.key } },
        body: { email: email.trim() },
      });
      if (data !== undefined) return data;
      const fields = (error as { errors?: { code: string }[] } | undefined)?.errors ?? [];
      const field = fields.find(({ code }) => FIELD_CODES.includes(code));
      throw new ApiError(response.status, field?.code ?? codeOf(error));
    },
    onSuccess: async () => {
      setEmail("");
      intent.renew();
      await refresh();
    },
    onError: () => input.current?.focus(),
  });

  const revoke = useMutation({
    // No automatic retry: the second attempt would answer 404 for a guest already removed.
    retry: false,
    mutationFn: async (userId: string) => {
      const { error, response } = await api.DELETE(
        "/api/v1/documents/{document_id}/members/{user_id}",
        { params: { path: { document_id: documentId, user_id: userId } } },
      );
      if (!response.ok) throw new ApiError(response.status, codeOf(error));
    },
    onSettled: refresh,
  });

  const code = invite.error instanceof ApiError ? invite.error.code : null;
  const refused = code !== null && FIELD_CODES.includes(code);
  const fieldMessage = incomplete
    ? "guests.addressMissing"
    : refused
      ? `guests.errors.${code}`
      : null;
  const otherError = revoke.error ?? (refused ? null : invite.error);
  const message = otherError === null ? null : documentErrorKey(otherError);
  const date = new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium" });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (invite.isPending) return;
    revoke.reset();
    if (!/^\S+@\S+$/.test(email.trim())) {
      setIncomplete(true);
      input.current?.focus();
      return;
    }
    invite.mutate();
  };

  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{t("guests.title")}</h2>
      <p className="muted">{t("guests.intro")}</p>
      {guests.isPending && <p role="status">{t("auth.loading")}</p>}
      {guests.isError && (
        <LoadError
          error={guests.error}
          messageKey={documentErrorKey(guests.error) ?? "documents.errors.generic"}
          onRetry={() => void guests.refetch()}
        />
      )}
      {message !== null && <p role="alert">{t(message)}</p>}
      {guests.data?.length === 0 && <p>{t("guests.empty")}</p>}
      {guests.data !== undefined && guests.data.length > 0 && (
        <ul aria-label={t("guests.title")} className="list-none p-0">
          {guests.data.map((guest) => (
            <li
              key={guest.user_id}
              className="flex items-center gap-3 border-0 border-t border-dotted border-rule py-2"
            >
              <span className="min-w-0 flex-1">
                {guest.display_name}
                <br />
                <span className="text-sm text-muted">
                  {t("guests.since", { date: date.format(new Date(guest.invited_at)) })}
                </span>
              </span>
              <Button
                variant="quiet"
                aria-disabled={revoke.isPending}
                aria-label={t("guests.removeOf", { name: guest.display_name })}
                onClick={() => {
                  const name = guest.display_name;
                  if (revoke.isPending || !window.confirm(t("guests.confirm", { name }))) return;
                  invite.reset();
                  revoke.mutate(guest.user_id);
                }}
              >
                {t("guests.remove")}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {/* A sealed document accepts no invitation; removing an access stays possible. */}
      {sealed && <p>{t("guests.sealed")}</p>}
      {!sealed && guests.data !== undefined && (
        <form noValidate aria-labelledby={`${id}-title`} onSubmit={submit}>
          <p className="field">
            <label htmlFor={`${id}-email`}>{t("guests.address")}</label>
            <input
              ref={input}
              id={`${id}-email`}
              type="text"
              inputMode="email"
              autoComplete="off"
              maxLength={320}
              value={email}
              {...(fieldMessage !== null && {
                "aria-invalid": true,
                "aria-describedby": `${id}-why`,
              })}
              onChange={(event) => {
                setEmail(event.target.value);
                setIncomplete(false);
                invite.reset();
                intent.renew();
              }}
            />
            {fieldMessage !== null && (
              <span id={`${id}-why`} role="alert">
                {t(fieldMessage)}
              </span>
            )}
          </p>
          <Button type="submit" variant="primary" aria-disabled={invite.isPending}>
            {t("guests.invite")}
          </Button>
          {invite.isSuccess && <p role="status">{t("guests.invited")}</p>}
        </form>
      )}
    </section>
  );
}
