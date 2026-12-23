import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { ApiError, ORGANIZATION_HEADER } from "../../api/client";
import { PendingInvitations } from "../invitations/PendingInvitations";
import { findMembership } from "./activeOrganization";
import { ScreenTitle } from "./ScreenTitle";
import { useSession } from "./SessionProvider";

export function HomeScreen() {
  const { t } = useTranslation();
  const { me } = useSession();
  // The Workspace renders the routes once the profile is loaded.
  if (me.data === undefined) return null;
  return (
    <>
      <ScreenTitle title={t("session.greeting", { name: me.data.display_name })} />
      {me.data.memberships.length === 0 && <p>{t("session.noMembership")}</p>}
      <PendingInvitations invitations={me.data.pending_invitations} />
      <OrganizationOverview />
    </>
  );
}

function OrganizationOverview() {
  const { t } = useTranslation();
  const { api, me, activeOrganizationId } = useSession();
  const membership = me.data && findMembership(me.data, activeOrganizationId);
  const organization = useQuery({
    queryKey: ["organization", activeOrganizationId],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const id = activeOrganizationId ?? "";
      const { data, response } = await api.GET("/api/v1/organizations/{org_id}", {
        params: { path: { org_id: id }, header: { [ORGANIZATION_HEADER]: id } },
      });
      if (data === undefined) throw new ApiError(response.status);
      return data;
    },
  });

  if (membership === undefined) return null;
  return (
    <section aria-labelledby="active-organization">
      <h2 id="active-organization">{membership.organization.name}</h2>
      {membership.organization.is_main && <p className="muted">{t("session.mainOrganization")}</p>}
      {organization.isError && <p role="alert">{t("session.organizationError")}</p>}
      {organization.data !== undefined && (
        <p>{t("session.hostingCountry", { country: organization.data.hosting_country })}</p>
      )}
      <h3>{t("session.myRoles")}</h3>
      <ul>
        {membership.roles.map((role) => (
          <li key={role}>{t(`roles.${role}`, { defaultValue: role })}</li>
        ))}
      </ul>
      {/* API-04: `can` tells what to offer; the second factor is checked by the API. */}
      {organization.data?.can.manage_members === true && (
        <p>
          <Link to="/members">{t("members.open")}</Link>
        </p>
      )}
      {/* Hypothesis 1 (E10.5c): the API checks `policy.manage` and the second factor. */}
      {organization.data?.can.manage_settings === true && (
        <p>
          <Link to="/publication-policies">{t("policies.open")}</Link>
        </p>
      )}
    </section>
  );
}
