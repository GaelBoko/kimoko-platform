import "./globals.css";

import type { Metadata } from "next";
import type { ReactNode } from "react";

import { fill, language, messages } from "./i18n";

const app = messages.app.name;

export const metadata: Metadata = {
  title: { default: app, template: `%s – ${app}` },
  description: messages.portal.intro,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  const t = messages.portal;
  return (
    <html lang={language}>
      <body>
        <a className="skip" href="#content">
          {t.skip}
        </a>
        <header className="site-bar">
          <nav aria-label={t.navigation}>
            <a className="brand" href="/">
              {app}
            </a>
            <a href="/">{t.home}</a>
          </nav>
        </header>
        <main id="content" tabIndex={-1}>
          {children}
        </main>
        <footer className="site-footer">
          <p>{fill(t.footer, { app })}</p>
        </footer>
      </body>
    </html>
  );
}
