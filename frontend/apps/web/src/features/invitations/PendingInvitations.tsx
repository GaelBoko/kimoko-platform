// Invitations waiting for my answer (E1.5e, H-28), listed by GET /me. Accepting one makes me a
// member of that organization with the proposed roles; it then appears in the organization
// selector. Nothing happens without my explicit click.
import type { components } from "@kimoko/api-private";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { dateFormat } from "../../dateFormat";

type PendingInvitation = components["schemas"]["PendingInvitationOut"];

export function acceptErrorKey(error: unknown): string {
  return error instanceof ApiError && error.status === 404
    ? "invitations.pending.errors.NOT_FOUND"
    : "invitations.pending.errors.generic";
}

export function PendingInvitations({ invitations }: { invitations: PendingInvitation[] }) {
  const { t } = useTranslation();
  const id = useId();
  if (invitations.length === 0) return null;
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>{t("invitations.pending.title")}</h2>
      <ul>
        {invitations.map((invitation) => (
          <InvitationItem key={invitation.id} invitation={invitation} />
        ))}
      </ul>
    </section>
  );
}

function InvitationItem({ invitation }: { invitation: PendingInvitation }) {
  const { t, i18n } = useTranslation();
  const { api, selectOrganization } = useSession();
  const queryClient = useQueryClient();
  const organization = invitation.organization.name;
  // One key per invitation: accepting again after a lost answer replays the first 200 instead
  // of a 404 (the invitation is no longer pending), E2.5b.
  const { key } = useIdempotencyKey();

  const accept = useMutation({
    mutationFn: async () => {
      const { data, error, response } = await api.POST(
        "/api/v1/me/invitations/{invitation_id}:accept",
        {
          params: { path: { invitation_id: invitation.id }, header: { [IDEMPOTENCY_HEADER]: key } },
        },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: async (membership) => {
      await queryClient.invalidateQueries({ queryKey: ["me"] });
      selectOrganization(membership.organization.id);
    },
    // A stale invitation (expired, already accepted elsewhere) leaves the list.
    onError: () => void queryClient.invalidateQueries({ queryKey: ["me"] }),
  });

  const roles = invitation.roles.map((role) => t(`roles.${role}`, { defaultValue: role }));
  return (
    <li>
      <p>
        <strong>{t("invitations.pending.item", { organization })}</strong>
      </p>
      <p>
        {roles.length === 0
          ? t("invitations.pending.noRole")
          : t("invitations.pending.roles", { roles: roles.join(", ") })}
      </p>
      <p className="muted">
        {t("invitations.pending.expires", {
          date: dateFormat(i18n.language, { dateStyle: "medium" }).format(
            new Date(invitation.expires_at),
          ),
        })}
      </p>
      {accept.isPending && <p role="status">{t("app.working")}</p>}
      {accept.isError && <p role="alert">{t(acceptErrorKey(accept.error))}</p>}
      <button
        type="button"
        aria-disabled={accept.isPending}
        onClick={() => !accept.isPending && accept.mutate()}
      >
        {t("invitations.pending.accept", { organization })}
      </button>
    </li>
  );
}
