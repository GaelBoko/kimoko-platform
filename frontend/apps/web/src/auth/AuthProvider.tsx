// Sign-in state of the private application (ARCHITECTURE.md §16.2): OpenID Connect
// Authorization Code + PKCE through oidc-client-ts. The access token is short-lived and kept in
// memory only (never in localStorage); it is renewed with the rotating refresh token. Only the
// PKCE verifier and state survive the redirect, in sessionStorage, until the callback.
import {
  InMemoryWebStorage,
  type SigninRedirectArgs,
  type User,
  UserManager,
  WebStorageStateStore,
} from "oidc-client-ts";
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

import { CALLBACK_PATH, MFA_ACR_VALUE, type OidcConfig } from "./config";
import { FIRST_RETRY_MS, isOutage, isRefusal, LONGEST_RETRY_MS } from "./renewal";

/** The part of `UserManager` the application relies on (a fake replaces it in tests). */
export interface AuthClient {
  getUser(): Promise<User | null>;
  signinRedirect(args?: SigninRedirectArgs): Promise<void>;
  signinRedirectCallback(url?: string): Promise<User>;
  signinSilent(): Promise<User | null>;
  signoutRedirect(): Promise<void>;
  removeUser(): Promise<void>;
  /** Asked before leaving the application: the browser's error page offers no way back. */
  reachable(): Promise<boolean>;
  /** The state sent with the request answered at `url`, which it leaves in place. */
  returnState(url: string): Promise<unknown>;
  events: {
    addUserLoaded(cb: (user: User) => void): () => void;
    addUserUnloaded(cb: () => void): () => void;
    addAccessTokenExpiring(cb: () => void): () => void;
  };
}

const REQUEST_TIMEOUT_S = 10;

class KimokoUserManager extends UserManager implements AuthClient {
  async reachable() {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_S * 1000);
    try {
      const { authority } = this.settings;
      // With CORS: an opaque answer would hide the 502 of a proxy.
      const response = await fetch(`${authority}/.well-known/openid-configuration`, {
        cache: "no-store",
        credentials: "omit",
        signal: controller.signal,
      });
      return response.ok;
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  async returnState(url: string): Promise<unknown> {
    return (await this._client.readSigninResponseState(url)).state.data;
  }
}

export function createAuthClient(config: OidcConfig): UserManager & AuthClient {
  return new KimokoUserManager({
    authority: config.authority,
    metadata: config.metadata,
    client_id: config.clientId,
    redirect_uri: config.redirectUri,
    post_logout_redirect_uri: config.postLogoutRedirectUri,
    response_type: "code",
    scope: "openid",
    userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
    // The library's default is localStorage (ARCHITECTURE.md §16.2).
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
    // The provider renews: the library would not share its renewal with the waiting requests.
    automaticSilentRenew: false,
    requestTimeoutInSeconds: REQUEST_TIMEOUT_S,
  });
}

export type AuthStatus = "loading" | "anonymous" | "authenticated";

/** Why the user is anonymous, to tell them (a failed callback, an expired session). */
export type AuthNotice = "callbackError" | "sessionExpired" | "unreachable" | null;

export interface AuthState {
  status: AuthStatus;
  notice: AuthNotice;
  /**
   * Token for a request, renewed first when it has expired or is the one the API `refused`.
   * Null: the session is over. Rejects when the identity service cannot be reached.
   */
  accessToken(refused?: string): Promise<string | null>;
  /** Both leave the application; false: still here, the identity service is out of reach. */
  login(options?: { secondFactor?: boolean }): Promise<boolean>;
  /** `beforeLeaving` runs once the service has answered; false from it also gives up leaving. */
  logout(beforeLeaving?: () => Promise<boolean>): Promise<boolean>;
  /** The API refused the token (401): the session is over. */
  expire(): void;
}

/** An address of this application, never another origin. */
function returnPath(state: unknown): string {
  return typeof state === "string" && /^\/(?![/\\])/.test(state) ? state : "/";
}

async function finishSignIn(client: AuthClient, url: string) {
  // Read first: the library erases the state before it exchanges the code.
  const state = await client.returnState(url).catch(() => null);
  try {
    const user = await client.signinRedirectCallback(url);
    return { user, path: returnPath(user.state), notice: null };
  } catch (error) {
    // The details stay out of the interface. Offline, the sign-in screen says so by itself.
    const answered = new URL(url).searchParams.has("error") || !isOutage(error);
    const notice: AuthNotice = answered ? "callbackError" : "unreachable";
    return { user: null, path: returnPath(state), notice };
  }
}

const AuthContext = createContext<AuthState | null>(null);

interface AuthProviderProps {
  client: AuthClient;
  /** Current address; defaults to the browser's. */
  location?: Pick<Location, "pathname" | "href">;
  /** Replaces the callback address once the code is exchanged. */
  replaceUrl?: (path: string) => void;
  children: ReactNode;
}

export function AuthProvider({ client, location, replaceUrl, children }: AuthProviderProps) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [notice, setNotice] = useState<AuthNotice>(null);
  const user = useRef<User | null>(null);
  // The code is single-use: the exchange must run once even if the effect runs twice
  // (React StrictMode in development).
  const callback = useRef<ReturnType<typeof finishSignIn> | null>(null);
  const mounted = useRef(false);
  // Signed out or expired: a renewal still on its way must not open the session again.
  const closed = useRef(false);
  const renewal = useRef<Promise<string | null> | null>(null);
  const retry = useRef<{ due: boolean; delay: number; timer?: number }>({
    due: false,
    delay: FIRST_RETRY_MS,
  });

  const expire = useCallback(() => {
    if (closed.current) return;
    closed.current = true;
    user.current = null;
    setNotice("sessionExpired");
    setStatus("anonymous");
    void client.removeUser();
  }, [client]);

  /** One renewal at a time, shared by all who wait for it. */
  const renew = useCallback((): Promise<string | null> => {
    const attempt = async (): Promise<string | null> => {
      window.clearTimeout(retry.current.timer);
      try {
        const renewed = await client.signinSilent();
        if (closed.current) {
          // The library has just stored the new tokens.
          void client.removeUser();
          return null;
        }
        if (!mounted.current) return null;
        user.current = renewed;
        retry.current = { due: false, delay: FIRST_RETRY_MS };
        return renewed?.access_token ?? null;
      } catch (error) {
        if (closed.current || !mounted.current) return null;
        if (isRefusal(error)) {
          expire();
          return null;
        }
        const { delay } = retry.current;
        retry.current = { due: true, delay: Math.min(delay * 2, LONGEST_RETRY_MS) };
        // Offline, the `online` event starts the next try.
        if (navigator.onLine) {
          retry.current.timer = window.setTimeout(() => void renew().catch(() => null), delay);
        }
        // Not the original error: it may quote the answer or hold the refresh token.
        throw new TypeError("The identity service cannot be reached");
      }
    };
    if (closed.current || user.current === null) return Promise.resolve(null);
    if (!user.current.refresh_token) {
      expire();
      return Promise.resolve(null);
    }
    renewal.current ??= attempt().finally(() => {
      renewal.current = null;
    });
    return renewal.current;
  }, [client, expire]);

  useEffect(() => {
    const where = location ?? window.location;
    const replace = replaceUrl ?? ((path: string) => window.history.replaceState(null, "", path));
    let active = true;
    mounted.current = true;
    const signedIn = (loaded: User | null) => {
      if (!active || (loaded && closed.current)) return;
      user.current = loaded && !loaded.expired ? loaded : null;
      setStatus(user.current ? "authenticated" : "anonymous");
    };
    const start = async () => {
      if (where.pathname === CALLBACK_PATH) {
        callback.current ??= finishSignIn(client, where.href);
        const back = await callback.current;
        replace(back.path);
        if (active) setNotice(back.notice);
        signedIn(back.user);
        return;
      }
      signedIn(await client.getUser());
    };
    void start();
    const unsubscribe = [
      client.events.addUserLoaded((loaded) => signedIn(loaded)),
      client.events.addUserUnloaded(() => signedIn(null)),
      client.events.addAccessTokenExpiring(() => void renew().catch(() => null)),
    ];
    const online = () => {
      if (!retry.current.due) return;
      retry.current.delay = FIRST_RETRY_MS;
      void renew().catch(() => null);
    };
    window.addEventListener("online", online);
    return () => {
      active = false;
      mounted.current = false;
      window.clearTimeout(retry.current.timer);
      window.removeEventListener("online", online);
      unsubscribe.forEach((stop) => stop());
    };
  }, [client, location, replaceUrl, renew]);

  const accessToken = useCallback(
    async (refused?: string) => {
      const current = user.current;
      if (current === null) return null;
      return current.expired || current.access_token === refused ? renew() : current.access_token;
    },
    [renew],
  );

  const login = useCallback(
    async (options?: { secondFactor?: boolean }) => {
      if (!(await client.reachable())) return false;
      // Step-up (SEC-01, H-27): the realm maps acr `mfa` to the level that asks for the second
      // factor, even when a session without it is still open.
      // A reload or an expired session comes back to the screen it left.
      const { pathname, search } = window.location;
      const from = pathname === CALLBACK_PATH ? "/" : returnPath(pathname + search);
      await client.signinRedirect({
        ...(options?.secondFactor && { acr_values: MFA_ACR_VALUE }),
        ...(from !== "/" && { state: from }),
      });
      return true;
    },
    [client],
  );

  const logout = useCallback(
    async (beforeLeaving?: () => Promise<boolean>) => {
      // The library forgets the user before it leaves: too late to find out.
      if (!(await client.reachable())) return false;
      if (beforeLeaving !== undefined && !(await beforeLeaving())) return false;
      closed.current = true;
      window.clearTimeout(retry.current.timer);
      try {
        await client.signoutRedirect();
        return true;
      } catch (error) {
        closed.current = false;
        throw error;
      }
    },
    [client],
  );

  const value = useMemo<AuthState>(
    () => ({ status, notice, accessToken, login, logout, expire }),
    [status, notice, accessToken, login, logout, expire],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const state = useContext(AuthContext);
  if (state === null) throw new Error("useAuth must be used inside <AuthProvider>");
  return state;
}
