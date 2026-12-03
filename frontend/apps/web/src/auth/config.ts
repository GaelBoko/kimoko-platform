// OpenID Connect settings of the private application (ARCHITECTURE.md §16.2, SECURITY_MODEL.md §3).
// Client `kimoko-web`: public client, Authorization Code + PKCE (S256), redirect URIs
// `${KIMOKO_APP_URL}/*` in infra/keycloak/realm-kimoko.json.

export const CLIENT_ID = "kimoko-web";
export const REALM = "kimoko";
export const CALLBACK_PATH = "/auth/callback";
/** `acr_values` asked for a step-up to the second factor (realm `acr.loa.map`, H-27). */
export const MFA_ACR_VALUE = "mfa";

export interface OidcConfig {
  authority: string;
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
  return {
    authority,
    clientId: CLIENT_ID,
    redirectUri: `${location.origin}${CALLBACK_PATH}`,
    postLogoutRedirectUri: `${location.origin}/`,
  };
}
