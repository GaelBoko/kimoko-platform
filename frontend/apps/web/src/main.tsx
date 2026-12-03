import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { shouldRetry } from "./api/client";
import { App } from "./App";
import { AuthProvider, createAuthClient } from "./auth/AuthProvider";
import { oidcConfig } from "./auth/config";
import i18next from "./i18n";
import "./styles.css";

document.title = i18next.t("app.name");

const container = document.getElementById("root");
if (container === null) {
  throw new Error("#root element is missing");
}

const authClient = createAuthClient(
  oidcConfig(window.location, import.meta.env.VITE_OIDC_AUTHORITY),
);
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: shouldRetry, refetchOnWindowFocus: false } },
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
