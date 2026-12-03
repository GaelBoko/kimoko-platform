// Signed-in frame: header (active organization, account, sign-out), second-factor banner and
// the active organization overview. Later screens (Members, E1.6b) render inside it.
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { ApiError, ORGANIZATION_HEADER } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { findMembership, type Me } from "./activeOrganization";
import { useSession } from "./SessionProvider";

export function Workspace() {
  const { t } = useTranslation();
  const { me } = useSession();

  if (me.isPending) return <p role="status">{t("auth.loading")}</p>;
  if (me.isError) {
    return (
      <main>
        <p role="alert">{t("session.loadError")}</p>
        <button type="button" onClick={() => void me.refetch()}>
          {t("session.retry")}
        </button>
      </main>
    );
  }
  return (
    <>
      <Header me={me.data} />
      <main>
        <SecondFactorBanner />
        <h1>{t("session.greeting", { name: me.data.display_name })}</h1>
        {me.data.memberships.length === 0 ? (
          <p>{t("session.noMembership")}</p>
        ) : (
          <OrganizationOverview me={me.data} />
        )}
      </main>
    </>
  );
}

function Header({ me }: { me: Me }) {
  const { t } = useTranslation();
  const auth = useAuth();
  const { activeOrganizationId, selectOrganization } = useSession();
  return (
    <header>
      <span className="brand">{t("app.name")}</span>
      {me.memberships.length > 0 && (
        <label>
          {t("session.activeOrganization")}{" "}
          <select
            value={activeOrganizationId ?? ""}
            onChange={(event) => selectOrganization(event.target.value)}
          >
            {me.memberships.map(({ organization }) => (
              <option key={organization.id} value={organization.id}>
                {organization.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <span className="account">{me.email}</span>
      <button type="button" onClick={() => void auth.logout()}>
        {t("auth.logout")}
      </button>
    </header>
  );
}

export function SecondFactorBanner() {
  const { t } = useTranslation();
  const auth = useAuth();
  const { secondFactorRequired } = useSession();
  if (!secondFactorRequired) return null;
  return (
    <div role="alert">
      <p>{t("mfa.required")}</p>
      <button type="button" onClick={() => void auth.login({ secondFactor: true })}>
        {t("mfa.reconnect")}
      </button>
    </div>
  );
}

function OrganizationOverview({ me }: { me: Me }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const membership = findMembership(me, activeOrganizationId);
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
    </section>
  );
}
