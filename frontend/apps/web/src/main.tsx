import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { shouldRetry } from "./api/client";
import { App } from "./App";
import { AuthProvider, createAuthClient } from "./auth/AuthProvider";
import { oidcConfig } from "./auth/config";
import { warmDateFormat } from "./dateFormat";
import i18next from "./i18n";
import { purgeSynced } from "./offline/localData";
import { updates } from "./offline/serviceWorker";
import "./styles.css";

document.title = i18next.t("app.name");
warmDateFormat(i18next.language);

const container = document.getElementById("root");
if (container === null) {
  throw new Error("#root element is missing");
}

const authClient = createAuthClient(
  oidcConfig(window.location, import.meta.env.VITE_OIDC_AUTHORITY),
);
// Mutations retry too (network failure, 5xx): a POST action resends its Idempotency-Key, so
// the API replays the first answer (E2.5b); PUT and DELETE are idempotent by themselves.
const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: shouldRetry, refetchOnWindowFocus: false },
    mutations: { retry: shouldRetry },
  },
});

createRoot(container).render(
  <StrictMode>
    <AuthProvider client={authClient}>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </AuthProvider>
  </StrictMode>,
);

// SEC-17. After the first display, which must not wait for the local database.
window.addEventListener("load", () => void purgeSynced(), { once: true });
if (import.meta.env.PROD) void updates.start();
