// What is about to go gives its focus to `to`, if it has it (a "Réessayer" that leaves with its
// message): the keyboard does not start again from the top of the page.
import { type ReactNode, type RefObject, useLayoutEffect, useRef } from "react";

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
