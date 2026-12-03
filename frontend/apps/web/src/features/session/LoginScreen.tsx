import { useTranslation } from "react-i18next";

import { useAuth } from "../../auth/AuthProvider";

export function LoginScreen() {
  const { t } = useTranslation();
  const auth = useAuth();
  return (
    <main>
      <h1>{t("app.name")}</h1>
      <p>{t("auth.welcome", { name: t("app.name") })}</p>
      {auth.notice !== null && <p role="alert">{t(`auth.${auth.notice}`)}</p>}
      <p>{t("auth.intro")}</p>
      <button type="button" onClick={() => void auth.login()}>
        {t("auth.login")}
      </button>
    </main>
  );
}
