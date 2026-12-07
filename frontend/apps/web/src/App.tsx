import { RouterProvider } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "./auth/AuthProvider";
import { LoginScreen } from "./features/session/LoginScreen";
import { SessionProvider } from "./features/session/SessionProvider";
import { createAppRouter } from "./routes/router";

export function App() {
  const { t } = useTranslation();
  const auth = useAuth();
  if (auth.status === "loading") return <p role="status">{t("auth.loading")}</p>;
  if (auth.status === "anonymous") return <LoginScreen />;
  return (
    <SessionProvider>
      <Screens />
    </SessionProvider>
  );
}

// Created once the session is open: the router reads the address after the sign-in callback.
function Screens() {
  const [router] = useState(createAppRouter);
  return <RouterProvider router={router} />;
}
