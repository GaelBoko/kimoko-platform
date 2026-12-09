// OpenID Connect settings of the private application (ARCHITECTURE.md §16.2, SECURITY_MODEL.md §3).
// Client `kimoko-web`: public client, Authorization Code + PKCE (S256), redirect URIs
// `${KIMOKO_APP_URL}/*` in infra/keycloak/realm-kimoko.json.

export const CLIENT_ID = "kimoko-web";
export const REALM = "kimoko";
export const CALLBACK_PATH = "/auth/callback";
/** `acr_values` asked for a step-up to the second factor (realm `acr.loa.map`, H-27). */
export const MFA_ACR_VALUE = "mfa";

/** The endpoints of the identity service, known without asking its discovery document. */
export interface OidcMetadata {
  issuer: string;
  authorization_endpoint: string;
  token_endpoint: string;
  end_session_endpoint: string;
  userinfo_endpoint: string;
  jwks_uri: string;
}

export interface OidcConfig {
  authority: string;
  /** Static: the sign-in callback no longer waits for a `.well-known` round trip (F14). */
  metadata: OidcMetadata;
  clientId: string;
  redirectUri: string;
  postLogoutRedirectUri: string;
}

interface AppLocation {
  protocol: string;
  host: string;
  origin: string;
}

/**
 * Builds the settings from the page address. The identity service lives next to the
 * application, `app.<domain>` → `auth.<domain>` (same convention as infra/caddy/Caddyfile), so
 * one image serves every environment; `authorityOverride` (build variable
 * `VITE_OIDC_AUTHORITY`) replaces it when an installation departs from the convention.
 */
export function oidcConfig(location: AppLocation, authorityOverride?: string): OidcConfig {
  let authority = authorityOverride?.trim();
  if (!authority) {
    if (!location.host.startsWith("app.")) {
      throw new Error(
        `Cannot derive the identity service from host "${location.host}": set VITE_OIDC_AUTHORITY`,
      );
    }
    authority = `${location.protocol}//auth.${location.host.slice("app.".length)}/realms/${REALM}`;
  }
  const openid = `${authority}/protocol/openid-connect`;
  return {
    authority,
    // Keycloak's fixed paths (realm `kimoko`); the library still checks the token issuer
    // against `issuer`. Checked against the real discovery document in the audit of F14.
    metadata: {
      issuer: authority,
      authorization_endpoint: `${openid}/auth`,
      token_endpoint: `${openid}/token`,
      end_session_endpoint: `${openid}/logout`,
      userinfo_endpoint: `${openid}/userinfo`,
      jwks_uri: `${openid}/certs`,
    },
    clientId: CLIENT_ID,
    redirectUri: `${location.origin}${CALLBACK_PATH}`,
    postLogoutRedirectUri: `${location.origin}/`,
  };
}
