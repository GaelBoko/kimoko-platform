/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Identity service when it is not `auth.<domain>` next to `app.<domain>` (src/auth/config.ts). */
  readonly VITE_OIDC_AUTHORITY?: string;
}
