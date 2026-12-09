// The single `h1` of a screen; the tab title repeats it.
import { type ReactNode, useEffect } from "react";
import { useTranslation } from "react-i18next";

export function ScreenTitle({ title, id }: { title: string; id?: string }): ReactNode {
  const { t } = useTranslation();
  const name = t("app.name");
  const tab = t("app.screenTitle", { screen: title, name });
  useEffect(() => {
    document.title = tab;
    return () => {
      document.title = name;
    };
  }, [tab, name]);
  return <h1 id={id}>{title}</h1>;
}
