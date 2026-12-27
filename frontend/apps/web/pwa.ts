// The installable application: web manifest, and a service worker that stores the application
// and nothing else (SECURITY_MODEL.md §16). Without a runtime cache, an answer of the private API
// can never be stored. Built for production only.
import type { VitePWAOptions } from "vite-plugin-pwa";

// By its path: this file is read by Node, which cannot load the sources of a workspace package.
import fr from "../../packages/i18n/locales/fr.json";

export const pwaOptions = {
  strategies: "generateSW",
  // Registered by src/offline/serviceWorker.ts: the plugin's own script reloads every tab.
  registerType: "prompt",
  injectRegister: false,
  // The icons are already in `globPatterns`.
  includeManifestIcons: false,
  workbox: {
    cleanupOutdatedCaches: true,
    globPatterns: ["**/*.{js,css,html,woff2,svg,png}"],
    navigateFallback: "/index.html",
    // Matched against the path and the query of an address opened in the browser.
    navigateFallbackDenylist: [/^\/api(?:[/?]|$)/, /^\/assets(?:[/?]|$)/],
  },
  manifest: {
    id: "/",
    name: fr.app.name,
    short_name: fr.app.name,
    lang: "fr",
    start_url: "/",
    scope: "/",
    display: "standalone",
    // `bar` and `paper` of theme.css: a manifest cannot read a CSS variable.
    theme_color: "#1A1E29",
    background_color: "#F6F5F1",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  },
} satisfies Partial<VitePWAOptions>;
