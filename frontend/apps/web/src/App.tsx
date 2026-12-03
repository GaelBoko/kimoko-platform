import { useTranslation } from "react-i18next";

import { useAuth } from "./auth/AuthProvider";
import { LoginScreen } from "./features/session/LoginScreen";
import { SessionProvider } from "./features/session/SessionProvider";
import { Workspace } from "./features/session/Workspace";

export function App() {
  const { t } = useTranslation();
  const auth = useAuth();
  if (auth.status === "loading") return <p role="status">{t("auth.loading")}</p>;
  if (auth.status === "anonymous") return <LoginScreen />;
  return (
    <SessionProvider>
      <Workspace />
    </SessionProvider>
  );
}
