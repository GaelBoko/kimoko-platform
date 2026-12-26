import type { Metadata } from "next";

import { Notice } from "../components/Notice";
import { messages } from "./i18n";

export const metadata: Metadata = { title: messages.portal.errors.notFound.title };

export default function NotFound() {
  return <Notice kind="notFound" href="/" />;
}
