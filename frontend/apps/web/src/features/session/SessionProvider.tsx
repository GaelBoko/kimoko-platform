// Signed-in session: API client, profile (`GET /me`), active organization and the pending
// request for a second factor. Server state lives in TanStack Query (CLAUDE.md §9.3).
import type { PrivateApiClient } from "@kimoko/api-private";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { ApiError, createApiClient } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { rememberPerson } from "../../offline/localData";
import {
  chooseActiveOrganization,
  type Me,
  readRememberedOrganization,
  rememberOrganization,
} from "./activeOrganization";

export interface Session {
  api: PrivateApiClient;
  me: UseQueryResult<Me>;
  activeOrganizationId: string | null;
  selectOrganization(organizationId: string): void;
  /** An answer asked for a second factor (403 MFA_REQUIRED). */
  secondFactorRequired: boolean;
}

const SessionContext = createContext<Session | null>(null);

interface SessionProviderProps {
  baseUrl?: string;
  children: ReactNode;
}

export function SessionProvider({ baseUrl, children }: SessionProviderProps) {
  const auth = useAuth();
  const [activeOrganizationId, setActiveOrganizationId] = useState<string | null>(null);
  const [secondFactorRequired, setSecondFactorRequired] = useState(false);
  const organization = useRef<string | null>(null);
  organization.current = activeOrganizationId;

  const { accessToken, expire } = auth;
  const api = useMemo(
    () =>
      createApiClient(
        {
          accessToken,
          organizationId: () => organization.current,
          onUnauthenticated: expire,
          onSecondFactorRequired: () => setSecondFactorRequired(true),
        },
        baseUrl ?? window.location.origin,
      ),
    [accessToken, expire, baseUrl],
  );

  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, response } = await api.GET("/api/v1/me");
      if (data === undefined) throw new ApiError(response.status);
      return data;
    },
  });

  const profile = me.data;
  useEffect(() => {
    if (profile === undefined) return;
    setActiveOrganizationId((current) =>
      chooseActiveOrganization(profile, current ?? readRememberedOrganization(profile.id)),
    );
  }, [profile]);

  const userId = profile?.id;
  useEffect(() => {
    if (userId === undefined || activeOrganizationId === null) return;
    void rememberPerson({ userId, organizationId: activeOrganizationId });
  }, [userId, activeOrganizationId]);

  const selectOrganization = useCallback(
    (organizationId: string) => {
      setActiveOrganizationId(organizationId);
      if (profile !== undefined) rememberOrganization(profile.id, organizationId);
    },
    [profile],
  );

  const value = useMemo<Session>(
    () => ({ api, me, activeOrganizationId, selectOrganization, secondFactorRequired }),
    [api, me, activeOrganizationId, selectOrganization, secondFactorRequired],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (session === null) throw new Error("useSession must be used inside <SessionProvider>");
  return session;
}
