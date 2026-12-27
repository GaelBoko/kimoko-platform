// "A new version is ready": shown on a change of screen only, so that nothing moves under what is
// being read or typed.
import { Button } from "@kimoko/ui";
import { useRouterState } from "@tanstack/react-router";
import { type RefObject, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "../features/documents/ConfirmDialog";
import { useOnline } from "../features/imports/useOnline";
import { updates, type UpdateState } from "./serviceWorker";

export function UpdateBanner({ main }: { main: RefObject<HTMLElement | null> }) {
  const { t } = useTranslation();
  const online = useOnline();
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const state = useSyncExternalStore(updates.subscribe, updates.getState);
  const [shown, setShown] = useState<UpdateState>("none");
  const [confirming, setConfirming] = useState(false);
  const screen = useRef<string | null>(null);

  // After the render, never with it: the status region must exist before its text to announce it.
  useEffect(() => {
    if (screen.current === pathname) return;
    screen.current = pathname;
    setShown(state);
  }, [pathname, state]);

  const name = t("app.name");
  return (
    <>
      {/* Without a version to announce, no region: a screen often has its own. */}
      {state !== "none" && (
        <div role="status">
          {shown !== "none" && (
            <div className="pub-note update">
              <p>{t(shown === "waiting" ? "update.ready" : "update.elsewhere", { name })}</p>
              <div>
                <Button onClick={() => setConfirming(true)}>
                  {t(shown === "waiting" ? "update.apply" : "update.reload")}
                </Button>
                <Button
                  variant="quiet"
                  onClick={() => {
                    updates.later();
                    setShown("none");
                    // The button leaves with the banner: the keyboard goes on from the screen.
                    main.current?.focus();
                  }}
                >
                  {t("update.later")}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
      <ConfirmDialog
        request={
          confirming
            ? {
                title: t("update.confirmTitle"),
                text: t("update.confirmText"),
                action: t("update.reload"),
                // Read again: a reload without the network may not bring the screen back.
                onConfirm: () => {
                  if (navigator.onLine) updates.apply();
                },
              }
            : null
        }
        onClose={() => setConfirming(false)}
        returnFocus={main}
        confirmDisabledReason={online ? undefined : t("update.offline")}
      />
    </>
  );
}
