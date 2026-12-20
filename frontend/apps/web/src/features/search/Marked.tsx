// Text with marked passages, rendered as React text (never as HTML). The first mark can take the
// focus and the scroll: the reader lands on the passage found (E9.3).
import { useEffect, useRef } from "react";

import type { Segment } from "./passages";

export function Marked({
  segments,
  landHere = false,
}: {
  segments: Segment[];
  landHere?: boolean;
}) {
  const first = useRef<HTMLElement>(null);
  const done = useRef(false);
  const present = segments.some((segment) => segment.mark);
  useEffect(() => {
    if (!landHere || !present || done.current) return;
    done.current = true;
    first.current?.scrollIntoView?.({ block: "center" });
    first.current?.focus({ preventScroll: true });
  }, [landHere, present]);
  let seen = false;
  return (
    <>
      {segments.map((segment, index) => {
        if (!segment.mark) return segment.text;
        const target = !seen;
        seen = true;
        return (
          <mark
            key={index}
            ref={target ? first : undefined}
            tabIndex={target && landHere ? -1 : undefined}
          >
            {segment.text}
          </mark>
        );
      })}
    </>
  );
}
