"use client";

import { defaultLanguage, type Language } from "@kimoko/i18n";
import { useState } from "react";

import { Button } from "./Button";
import { words } from "./trust";

/**
 * Stable reference of a published page (H-18) and its "Citer" button. Not shown anywhere yet:
 * the private API gives no public identifier.
 */
export function Citation({
  identifier,
  lang = defaultLanguage,
}: {
  identifier: string;
  lang?: Language;
}) {
  const t = words(lang);
  const [outcome, setOutcome] = useState<string | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(identifier);
      setOutcome(t.copied);
    } catch {
      setOutcome(t.copyFailed);
    }
  };
  return (
    <p className="flex flex-wrap items-center gap-3">
      <code className="[overflow-wrap:anywhere] select-all">{identifier}</code>
      <Button onClick={() => void copy()}>{t.cite}</Button>
      <span role="status">{outcome}</span>
    </p>
  );
}
