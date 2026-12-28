// Sign-out of a device that may keep drafts not sent yet: they exist nowhere else, so nothing is
// erased (SEC-17) before the person has been told.
import { useRef, useState } from "react";

import { useAuth } from "../../auth/AuthProvider";
import { countUnsentDrafts, eraseLocalData } from "../../offline/localData";
import { useLeave } from "./useLeave";

/** `null`: the device could not be read, which is never taken for "nothing left". */
type Unsent = Awaited<ReturnType<typeof countUnsentDrafts>>;

export function useSignOut(userId: string) {
  const { logout } = useAuth();
  const [warning, setWarning] = useState<{ unsent: Unsent } | null>(null);
  const [eraseFailed, setEraseFailed] = useState(false);
  // Set once erasing has failed: how many drafts the person had then agreed to lose.
  const agreed = useRef<number | null>(null);

  const leaving = useLeave(async (confirmed) => {
    setEraseFailed(false);
    const unsent = await countUnsentDrafts(userId);
    const total = unsent === null ? Infinity : unsent.total;
    if (!confirmed && total > (agreed.current ?? 0)) {
      setWarning({ unsent });
      return true;
    }
    let kept = false;
    const left = await logout(async () => {
      const erased = await eraseLocalData();
      // The second time, a device that cannot be erased no longer prevents from leaving.
      kept = !erased && agreed.current === null;
      if (kept) {
        agreed.current = total;
        setEraseFailed(true);
      }
      return !kept;
    });
    // Only an identity service out of reach is a failure to leave.
    return left || kept;
  });

  return { ...leaving, warning, closeWarning: () => setWarning(null), eraseFailed };
}
