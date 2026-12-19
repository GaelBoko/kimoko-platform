// Thumbnail of a page in review. Its link lives 60 s and is asked when the cell comes into view
// (a file of 1 000 pages must not ask for 1 000 links), then asked again if it expired.
import { useEffect, useRef, useState } from "react";

import { useImportFileLink } from "./imports";

export function Thumbnail({ importId, fileId }: { importId: string; fileId: string }) {
  const holder = useRef<HTMLSpanElement | null>(null);
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const node = holder.current;
    if (seen || node === null) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) setSeen(true);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [seen]);
  const link = useImportFileLink(importId, fileId, seen);
  // Expired link: the image fails to load, the next render asks for a new one.
  const [failed, setFailed] = useState(false);
  const { refetch } = link;
  useEffect(() => {
    if (failed) {
      setFailed(false);
      void refetch();
    }
  }, [failed, refetch]);
  return (
    <span ref={holder} className="import-thumb">
      {link.data === undefined ? (
        <span className="import-thumb-none" aria-hidden="true" />
      ) : (
        <img
          src={link.data}
          alt=""
          loading="lazy"
          width={120}
          height={160}
          onError={() => setFailed(true)}
        />
      )}
    </span>
  );
}
