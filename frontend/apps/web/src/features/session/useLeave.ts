// A button of an open session that leaves for the identity service (sign-out, second factor):
// never without the network, where the browser's error page would replace what is being typed.
import { useEffect, useState } from "react";

import { useOnline } from "../imports/useOnline";

/**
 * `redirect` answers false when the identity service cannot be reached. It is told whether the
 * person has just confirmed.
 */
export function useLeave(redirect: (confirmed: boolean) => Promise<boolean>) {
  const online = useOnline();
  const [state, setState] = useState<"idle" | "leaving" | "failed">("idle");
  useEffect(() => {
    if (!online) setState((current) => (current === "failed" ? "idle" : current));
  }, [online]);
  const leave = async (confirmed = false) => {
    // Read again: the screen may not know yet.
    if (state === "leaving" || !navigator.onLine) return;
    setState("leaving");
    let left = true;
    try {
      left = await redirect(confirmed);
    } finally {
      setState(left || !navigator.onLine ? "idle" : "failed");
    }
  };
  return { online, disabled: !online || state === "leaving", failed: state === "failed", leave };
}
