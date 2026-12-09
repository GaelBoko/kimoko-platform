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

/** The part of `UserManager` the application relies on (a fake replaces it in tests). */
export interface AuthClient {
  getUser(): Promise<User | null>;
  signinRedirect(args?: SigninRedirectArgs): Promise<void>;
  signinRedirectCallback(url?: string): Promise<User>;
  signoutRedirect(): Promise<void>;
  removeUser(): Promise<void>;
  events: {
    addUserLoaded(cb: (user: User) => void): () => void;
    addUserUnloaded(cb: () => void): () => void;
    addSilentRenewError(cb: (error: Error) => void): () => void;
  };
}

export function createAuthClient(config: OidcConfig): AuthClient {
  return new UserManager({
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
    automaticSilentRenew: true,
  });
}

export type AuthStatus = "loading" | "anonymous" | "authenticated";

/** Why the user is anonymous, to tell them (a failed callback, an expired session). */
export type AuthNotice = "callbackError" | "sessionExpired" | null;

export interface AuthState {
  status: AuthStatus;
  notice: AuthNotice;
  /** Current access token, read at each request (it changes when renewed). */
  accessToken(): string | null;
  login(options?: { secondFactor?: boolean }): Promise<void>;
  logout(): Promise<void>;
  /** The API refused the token (401): the session is over. */
  expire(): void;
}

/** An address of this application, never another origin. */
function returnPath(state: unknown): string {
  return typeof state === "string" && /^\/(?![/\\])/.test(state) ? state : "/";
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
  const callback = useRef<Promise<User> | null>(null);

  useEffect(() => {
    const where = location ?? window.location;
    const replace = replaceUrl ?? ((path: string) => window.history.replaceState(null, "", path));
    let active = true;
    const signedIn = (loaded: User | null) => {
      if (!active) return;
      user.current = loaded && !loaded.expired ? loaded : null;
      setStatus(user.current ? "authenticated" : "anonymous");
    };
    const start = async () => {
      if (where.pathname === CALLBACK_PATH) {
        try {
          callback.current ??= client.signinRedirectCallback(where.href);
          const loaded = await callback.current;
          replace(returnPath(loaded.state));
          signedIn(loaded);
        } catch {
          // Cancelled, replayed or expired code: the details stay out of the interface.
          replace("/");
          if (active) setNotice("callbackError");
          signedIn(null);
        }
        return;
      }
      signedIn(await client.getUser());
    };
    void start();
    const unsubscribe = [
      client.events.addUserLoaded((loaded) => signedIn(loaded)),
      client.events.addUserUnloaded(() => signedIn(null)),
      client.events.addSilentRenewError(() => {
        if (active) setNotice("sessionExpired");
        signedIn(null);
      }),
    ];
    return () => {
      active = false;
      unsubscribe.forEach((stop) => stop());
    };
  }, [client, location, replaceUrl]);

  const accessToken = useCallback(() => user.current?.access_token ?? null, []);

  const login = useCallback(
    async (options?: { secondFactor?: boolean }) => {
      // Step-up (SEC-01, H-27): the realm maps acr `mfa` to the level that asks for the second
      // factor, even when a session without it is still open.
      // A reload or an expired session comes back to the screen it left.
      const { pathname, search } = window.location;
      const from = pathname === CALLBACK_PATH ? "/" : returnPath(pathname + search);
      await client.signinRedirect({
        ...(options?.secondFactor && { acr_values: MFA_ACR_VALUE }),
        ...(from !== "/" && { state: from }),
      });
    },
    [client],
  );

  const logout = useCallback(async () => {
    await client.signoutRedirect();
  }, [client]);

  const expire = useCallback(() => {
    user.current = null;
    setNotice("sessionExpired");
    setStatus("anonymous");
    void client.removeUser();
  }, [client]);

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
