// "Inviter une personne" in the Members screen (E1.5e, H-28): an e-mail address and the roles
// granted when the person accepts. The API checks everything (permission, second factor,
// roles, existing member); a 403 MFA_REQUIRED raises the banner of the workspace.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { dateFormat } from "../../dateFormat";

const KNOWN_ERRORS = ["MEMBER_ALREADY_EXISTS", "VALIDATION_ERROR", "FORBIDDEN_ACTION"];

/** i18n key of the message for a failed invitation; null when the banner already says it. */
export function inviteErrorKey(error: unknown): string | null {
  const code = error instanceof ApiError ? error.code : null;
  if (code === "MFA_REQUIRED") return null;
  if (code !== null && KNOWN_ERRORS.includes(code)) return `invitations.invite.errors.${code}`;
  return "invitations.invite.errors.generic";
}

export function InviteForm({ organizationId, roles }: { organizationId: string; roles: string[] }) {
  const { t, i18n } = useTranslation();
  const { api } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const [email, setEmail] = useState("");
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  // One key per invitation being written: a retry (automatic or a new click after a lost
  // answer) replays it; editing the form or a success starts a new one (E2.5b).
  const intent = useIdempotencyKey();

  const invite = useMutation({
    mutationFn: async ({ key, ...body }: { email: string; roles: string[]; key: string }) => {
      const { data, error, response } = await api.POST(
        "/api/v1/organizations/{org_id}/invitations",
        {
          params: { path: { org_id: organizationId }, header: { [IDEMPOTENCY_HEADER]: key } },
          body,
        },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: () => {
      setEmail("");
      setSelected(new Set());
      intent.renew();
      void queryClient.invalidateQueries({ queryKey: ["members", organizationId] });
    },
  });

  const toggle = (role: string) => {
    intent.renew();
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(role)) next.delete(role);
      else next.add(role);
      return next;
    });
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled, not disabled: the focus stays on the button while sending.
    if (invite.isPending || email.trim() === "") return;
    invite.mutate({ email, roles: [...selected].sort(), key: intent.key });
  };
  const message = invite.isError ? inviteErrorKey(invite.error) : null;
  const sent = invite.data;

  return (
    <form onSubmit={submit} aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{t("invitations.invite.title")}</h2>
      <label>
        {t("invitations.invite.email")}{" "}
        <input
          type="email"
          required
          autoComplete="off"
          value={email}
          onChange={(event) => {
            intent.renew();
            setEmail(event.target.value);
          }}
        />
      </label>
      <fieldset>
        <legend>{t("invitations.invite.roles")}</legend>
        {roles.map((role) => (
          <label key={role}>
            <input type="checkbox" checked={selected.has(role)} onChange={() => toggle(role)} />{" "}
            {t(`roles.${role}`)}
          </label>
        ))}
      </fieldset>
      {invite.isPending && <p role="status">{t("app.working")}</p>}
      {message !== null && <p role="alert">{t(message)}</p>}
      {invite.isSuccess && sent !== undefined && (
        <p role="status">
          {t("invitations.invite.sent", {
            email: sent.email,
            date: dateFormat(i18n.language, { dateStyle: "medium" }).format(
              new Date(sent.expires_at),
            ),
          })}
        </p>
      )}
      <button type="submit" aria-disabled={invite.isPending || email.trim() === ""}>
        {t("invitations.invite.submit")}
      </button>
    </form>
  );
}
