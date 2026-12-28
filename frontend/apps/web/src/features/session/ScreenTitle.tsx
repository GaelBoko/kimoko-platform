// The single `h1` of a screen; the tab title repeats it.
import { type ReactNode, type Ref, useEffect } from "react";
import { useTranslation } from "react-i18next";

export function ScreenTitle({
  title,
  id,
  hint,
  headingRef,
}: {
  title: string;
  id?: string;
  /** Shown on pointing at the title: the whole of it, when the screen may cut it. */
  hint?: string | undefined;
  /** To give it the focus. */
  headingRef?: Ref<HTMLHeadingElement>;
}): ReactNode {
  const { t } = useTranslation();
  const name = t("app.name");
  const tab = title === name ? name : t("app.screenTitle", { screen: title, name });
  useEffect(() => {
    document.title = tab;
    return () => {
      document.title = name;
    };
  }, [tab, name]);
  return (
    <h1 id={id} title={hint} ref={headingRef} tabIndex={headingRef ? -1 : undefined}>
      {title}
    </h1>
  );
}
