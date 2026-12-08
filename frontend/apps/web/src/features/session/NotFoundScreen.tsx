import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { ScreenTitle } from "./ScreenTitle";

export function NotFoundScreen() {
  const { t } = useTranslation();
  return (
    <>
      <ScreenTitle title={t("notFound.title")} />
      <p>{t("notFound.message")}</p>
      <Link to="/">{t("notFound.home")}</Link>
    </>
  );
}
