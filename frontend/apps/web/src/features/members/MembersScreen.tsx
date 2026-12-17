// "Membres" screen of the active organization (E1.6b): list, roles, revocation
// (API_SPECIFICATION.md §8.1). The API decides everything (permission, second factor, last
// administrator); the screen only shows its answers. A 403 MFA_REQUIRED raises the banner of
// the workspace (SecondFactorBanner).
import type { components } from "@kimoko/api-private";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { InviteForm } from "../invitations/InviteForm";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { dateFormat } from "../../dateFormat";

type Member = components["schemas"]["MemberOut"];
type OrganizationSummary = components["schemas"]["OrganizationSummary"];

// Organization roles of phase 1 offered by the screen; the API checks them against the `role`
// table and answers 422 otherwise. `visitor` exists in the main organization only.
const ROLES = ["author", "archivist", "org_admin"] as const;

/** i18n key of the message for a failed change; null when the banner already says it. */
export function memberErrorKey(error: unknown): string | null {
  const code = error instanceof ApiError ? error.code : null;
  if (code === "MFA_REQUIRED") return null;
  if (code === "LAST_ORG_ADMIN" || code === "VALIDATION_ERROR" || code === "FORBIDDEN_ACTION") {
    return `members.errors.${code}`;
  }
  return "members.errors.generic";
}

export function MembersScreen({
  organization,
  onBack,
}: {
  organization: OrganizationSummary;
  onBack: () => void;
}) {
  const { t } = useTranslation();
  const { api } = useSession();
  const members = useInfiniteQuery({
    queryKey: ["members", organization.id],
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam }) => {
      const { data, error, response } = await api.GET("/api/v1/organizations/{org_id}/members", {
        params: {
          path: { org_id: organization.id },
          query: pageParam === null ? {} : { cursor: pageParam },
        },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    getNextPageParam: (page) => page.next_cursor,
  });
  const roles = organization.is_main ? ["visitor", ...ROLES] : [...ROLES];
  const error = members.isError ? memberErrorKey(members.error) : null;

  return (
    <section aria-labelledby="members-title">
      <button type="button" onClick={onBack}>
        {t("members.back")}
      </button>
      <ScreenTitle
        id="members-title"
        title={t("members.title", { organization: organization.name })}
      />
      <InviteForm organizationId={organization.id} roles={roles} />
      {members.isPending && <p role="status">{t("auth.loading")}</p>}
      {error !== null && (
        <LoadError
          error={members.error}
          messageKey={error}
          onRetry={() =>
            void (members.isFetchNextPageError ? members.fetchNextPage() : members.refetch())
          }
        />
      )}
      {members.data !== undefined && (
        <ul className="members">
          {members.data.pages
            .flatMap((page) => page.items)
            .map((member) => (
              <MemberItem
                key={member.user_id}
                member={member}
                organizationId={organization.id}
                roles={roles}
              />
            ))}
        </ul>
      )}
      {members.hasNextPage && (
        <button
          type="button"
          aria-disabled={members.isFetchingNextPage}
          onClick={() => !members.isFetchingNextPage && void members.fetchNextPage()}
        >
          {t("members.more")}
        </button>
      )}
    </section>
  );
}

function MemberItem({
  member,
  organizationId,
  roles,
}: {
  member: Member;
  organizationId: string;
  roles: string[];
}) {
  const { t, i18n } = useTranslation();
  const { api } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const [selected, setSelected] = useState(() => new Set(member.roles));
  const path = { org_id: organizationId, user_id: member.user_id };
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["members", organizationId] });
    void queryClient.invalidateQueries({ queryKey: ["me"] });
  };

  const save = useMutation({
    mutationFn: async (next: string[]) => {
      const { data, error, response } = await api.PUT(
        "/api/v1/organizations/{org_id}/members/{user_id}/roles",
        { params: { path }, body: { roles: next } },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: async () => {
      const { error, response } = await api.DELETE(
        "/api/v1/organizations/{org_id}/members/{user_id}",
        { params: { path } },
      );
      if (!response.ok) throw new ApiError(response.status, codeOf(error));
    },
    onSuccess: refresh,
  });

  const changed =
    selected.size !== member.roles.length || member.roles.some((role) => !selected.has(role));
  const failure = save.error ?? remove.error;
  const message = failure === null ? null : memberErrorKey(failure);
  const toggle = (role: string) =>
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(role)) next.delete(role);
      else next.add(role);
      return next;
    });
  const confirmRemove = () => {
    if (remove.isPending) return;
    if (window.confirm(t("members.confirmRemove", { name: member.display_name }))) {
      remove.mutate();
    }
  };

  return (
    <li aria-labelledby={`${id}-name`}>
      <p>
        <strong id={`${id}-name`}>{member.display_name}</strong>{" "}
        <span className="muted">{member.email}</span>
      </p>
      <p className="muted">
        {t("members.joined", {
          date: dateFormat(i18n.language, { dateStyle: "medium" }).format(
            new Date(member.joined_at),
          ),
        })}
      </p>
      <fieldset>
        <legend>{t("members.roles")}</legend>
        {roles.map((role) => (
          <label key={role}>
            <input type="checkbox" checked={selected.has(role)} onChange={() => toggle(role)} />{" "}
            {t(`roles.${role}`)}
          </label>
        ))}
      </fieldset>
      {message !== null && <p role="alert">{t(message)}</p>}
      <p role="status" className="empty:hidden">
        {save.isPending || remove.isPending
          ? t("app.working")
          : save.isSuccess && !changed
            ? t("members.saved")
            : ""}
      </p>
      <button
        type="button"
        aria-disabled={!changed || save.isPending}
        onClick={() => changed && !save.isPending && save.mutate([...selected].sort())}
      >
        {t("members.save")}
      </button>{" "}
      <button type="button" aria-disabled={remove.isPending} onClick={confirmRemove}>
        {t("members.remove")}
      </button>
    </li>
  );
}
