// A link may name a block of the page (`#block-<id>`, from the publication checks, E10.5b): once
// that block is drawn, it takes the focus and comes into view, once per opening of the page.
// After a frame: the change of screen gives the focus to `main` in the same commit (Workspace,
// parent effects run after this one), and the block must win (QA 2).
import { useEffect, useRef } from "react";

export function useBlockAnchor(blocks: readonly { id: string }[]) {
  const landed = useRef(false);
  useEffect(() => {
    if (landed.current) return;
    const hash = window.location.hash;
    if (!blocks.some((block) => `#block-${block.id}` === hash)) return;
    // Marked when done: a cleanup (Strict Mode, new blocks) cancels the frame, the next run retries.
    const frame = requestAnimationFrame(() => {
      landed.current = true;
      const element = document.getElementById(hash.slice(1));
      element?.scrollIntoView?.({ block: "start" });
      element?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [blocks]);
}
