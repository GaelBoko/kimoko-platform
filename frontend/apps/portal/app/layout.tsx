import type { Metadata } from "next";
import type { ReactNode } from "react";

import { language, messages } from "./i18n";

export const metadata: Metadata = { title: messages.app.name };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang={language}>
      <body>{children}</body>
    </html>
  );
}
