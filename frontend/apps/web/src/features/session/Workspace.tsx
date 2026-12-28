// Signed-in frame: header (navigation, active organization, account, sign-out), second-factor
// banner and the screen of the current route.
import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router";
import { useEffect, useId, useRef } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "../../auth/AuthProvider";
import { UpdateBanner } from "../../offline/UpdateBanner";
import type { Me } from "./activeOrganization";
import { useSession } from "./SessionProvider";
import { useLeave } from "./useLeave";

export function Workspace() {
  const { t } = useTranslation();
  const { me } = useSession();
  const main = useScreenFocus();

  if (me.isPending) return <p role="status">{t("auth.loading")}</p>;
  // A failed refresh keeps the screen, and what is being typed there.
  if (me.data === undefined) {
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
      <main ref={main} tabIndex={-1}>
        <SecondFactorBanner />
        <UpdateBanner main={main} />
        <Outlet />
      </main>
    </>
  );
}

// On a change of screen, the keyboard and screen reader user starts at the new content.
function useScreenFocus() {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const main = useRef<HTMLElement>(null);
  const previous = useRef(pathname);
  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    // Arrowing through the organization list changes the screen: the list keeps the focus.
    if (!(document.activeElement instanceof HTMLSelectElement)) main.current?.focus();
  }, [pathname]);
  return main;
}

function Header({ me }: { me: Me }) {
  const { t } = useTranslation();
  const auth = useAuth();
  const { online, disabled, failed, leave } = useLeave(auth.logout);
  const offlineId = useId();
  const navigate = useNavigate();
  const { activeOrganizationId, selectOrganization } = useSession();
  return (
    <header className="app-bar">
      <span className="brand">{t("app.name")}</span>
      <nav aria-label={t("navigation.label")}>
        <Link to="/" activeOptions={{ exact: true }}>
          {t("navigation.home")}
        </Link>
        {me.memberships.length > 0 && <Link to="/documents">{t("navigation.documents")}</Link>}
        {me.memberships.length > 0 && <Link to="/search">{t("navigation.search")}</Link>}
      </nav>
      <div className="account-row">
        {me.memberships.length > 0 && (
          <label>
            <span className="sr-only">{t("session.activeOrganization")}</span>
            <select
              value={activeOrganizationId ?? ""}
              onChange={(event) => {
                selectOrganization(event.target.value);
                // A document or a page of the previous organization would answer 404.
                void navigate({ to: "/" });
              }}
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
        <button
          type="button"
          aria-disabled={disabled}
          aria-describedby={online ? undefined : offlineId}
          onClick={() => void leave()}
        >
          {t("auth.logout")}
        </button>
      </div>
      {!online && (
        <p id={offlineId} className="import-offline">
          {t("auth.logoutOffline")}
        </p>
      )}
      {failed && <p role="alert">{t("auth.unreachableAgain")}</p>}
    </header>
  );
}

/** Named so that a screen whose action it interrupts can give it the focus. */
export const SECOND_FACTOR_BANNER_ID = "second-factor-banner";

export function SecondFactorBanner() {
  const { t } = useTranslation();
  const auth = useAuth();
  const { secondFactorRequired } = useSession();
  const { online, disabled, failed, leave } = useLeave(() => auth.login({ secondFactor: true }));
  const offlineId = useId();
  if (!secondFactorRequired) return null;
  return (
    <div role="alert" id={SECOND_FACTOR_BANNER_ID}>
      <p>{t("mfa.required")}</p>
      {!online && <p id={offlineId}>{t("mfa.offline")}</p>}
      {failed && <p>{t("auth.unreachableAgain")}</p>}
      <button
        type="button"
        aria-disabled={disabled}
        aria-describedby={online ? undefined : offlineId}
        onClick={() => void leave()}
      >
        {t("mfa.reconnect")}
      </button>
    </div>
  );
}
