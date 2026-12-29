// What is about to go gives its focus to `to`, if it has it (a "Réessayer" that leaves with its
// message): the keyboard does not start again from the top of the page.
import { type ReactNode, type RefObject, useEffect, useLayoutEffect, useRef } from "react";

import { SECOND_FACTOR_BANNER_ID } from "../session/Workspace";

/** The button of the second-factor banner, which says what to do after `403 MFA_REQUIRED`. */
export const secondFactorButton = () =>
  document.getElementById(SECOND_FACTOR_BANNER_ID)?.querySelector<HTMLElement>("button") ?? null;

/** Once a read asks for a second factor, the focus left on one of `from` goes to the banner. */
export function useSecondFactorFocus(required: boolean, ...from: RefObject<HTMLElement>[]) {
  const latest = useRef(from);
  latest.current = from;
  useEffect(() => {
    if (required && latest.current.some((ref) => ref.current === document.activeElement)) {
      secondFactorButton()?.focus();
    }
  }, [required]);
}

export function KeepFocus({ to, children }: { to: RefObject<HTMLElement>; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  // The cleanup of a layout effect runs before the nodes are taken out: the focus is still there.
  useLayoutEffect(
    () => () => {
      if (box.current?.contains(document.activeElement) === true) to.current?.focus();
    },
    [to],
  );
  return <div ref={box}>{children}</div>;
}
