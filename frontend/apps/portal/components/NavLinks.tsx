"use client";

import { usePathname } from "next/navigation";

/** The links of the bar. Only the current address needs the browser: the layout never sees it. */
export function NavLinks({ links }: { links: readonly { href: string; text: string }[] }) {
  const path = usePathname();
  return links.map(({ href, text }) => (
    <a key={href} href={href} aria-current={href === path ? "page" : undefined}>
      {text}
    </a>
  ));
}
