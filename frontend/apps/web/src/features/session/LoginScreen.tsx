// The way in. Without the network or the identity service, it says so and keeps the user here:
// the browser's error page would offer no way back.
import { Button } from "@kimoko/ui";
import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useTranslation } from "react-i18next";

import { useAuth } from "../../auth/AuthProvider";
import { useOnline } from "../imports/useOnline";
import { ScreenTitle } from "./ScreenTitle";

export function LoginScreen() {
  const { t } = useTranslation();
  const { login, notice } = useAuth();
  const online = useOnline();
  const [wasOffline, setWasOffline] = useState(!online);
  const [unreachable, setUnreachable] = useState(notice === "unreachable");
  const [failedAgain, setFailedAgain] = useState(false);
  const [busy, setBusy] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    setFailedAgain(false);
    if (online) return;
    setWasOffline(true);
    setUnreachable(false);
  }, [online]);

  const view = !online
    ? "offline"
    : unreachable
      ? "unreachable"
      : wasOffline
        ? "backOnline"
        : "signIn";

  const start = async () => {
    if (busy) return;
    setBusy(true);
    // Removed, then put back: a second failure is announced too.
    setFailedAgain(false);
    try {
      if (await login()) return;
      const next = navigator.onLine ? "unreachable" : "offline";
      flushSync(() => {
        setUnreachable(next === "unreachable");
        setFailedAgain(next === view);
      });
      if (next !== view) heading.current?.focus();
    } finally {
      setBusy(false);
    }
  };

  const name = t("app.name");
  const blocked = view === "offline" || view === "unreachable";
  return (
    <main className="gate">
      {blocked && <p className="gate-brand">{name}</p>}
      <ScreenTitle title={blocked ? t(`auth.${view}Title`) : name} headingRef={heading} />
      {/* Always there: a region must exist before its text to announce it. */}
      <div role="status">{view === "backOnline" && <p>{t("auth.backOnline")}</p>}</div>
      {blocked && failedAgain && <p role="alert">{t(`auth.${view}Again`)}</p>}
      {view === "signIn" && <p>{t("auth.welcome", { name })}</p>}
      {!blocked && notice !== null && notice !== "unreachable" && (
        <p role="alert">{t(`auth.${notice}`)}</p>
      )}
      <p>{blocked ? t(`auth.${view}Text`, { name }) : t("auth.intro")}</p>
      {blocked && <p>{t("auth.comeBack")}</p>}
      <Button variant="primary" aria-disabled={busy} onClick={() => void start()}>
        {t(blocked ? "session.retry" : "auth.login")}
      </Button>
    </main>
  );
}
