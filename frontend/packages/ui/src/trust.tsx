// Trust components (CLAUDE.md §9.3, ARCHITECTURE.md §16.4): the only rendering of status,
// origin, validation, "Non sourcé" and citation. They read the catalogue directly so that both
// applications can use them, server or client side. A colour never carries a meaning alone.
import { defaultLanguage, type Language, resources } from "@kimoko/i18n";
import { clsx } from "clsx";
import { useState } from "react";

import { Button } from "./Button";

const words = (lang: Language) => resources[lang].translation.trust;

export type ContentStatus = keyof ReturnType<typeof words>["statuses"];
export type ContentOrigin = keyof ReturnType<typeof words>["origins"];
export type ValidationLevel = keyof ReturnType<typeof words>["levels"];

const PATHS = {
  status: "M6 3h9l4 4v14H6zM15 3v4h4",
  origin: "M12 11.500a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7M5 20c1-4 4-6 7-6s6 2 7 6",
  proposed:
    "M12 4v2M12 18v2M4 12h2M18 12h2M6.500 6.500 8 8M16 16l1.500 1.500M17.500 6.500 16 8M8 16l-1.500 1.500",
  under_review: "M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13M15.500 15.500 20 20",
  validated: "m5 12 5 5 9-10",
  contested: "M12 4 21 20H3zM12 10v4M12 17v.500",
  rejected: "M6 6l12 12M18 6 6 18",
  seal: "M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3",
};

function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
      className="size-4 shrink-0 fill-none stroke-current"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

export function ContentBadges({
  status,
  origin,
  validation,
  lang = defaultLanguage,
}: {
  status: ContentStatus;
  origin: ContentOrigin;
  validation: ValidationLevel;
  lang?: Language;
}) {
  const t = words(lang);
  const warns = validation === "contested" || validation === "rejected";
  const items = [
    { icon: "status", name: t.status, value: t.statuses[status], warn: false },
    { icon: "origin", name: t.origin, value: t.origins[origin], warn: false },
    { icon: validation, name: t.validation, value: t.levels[validation], warn: warns },
  ] as const;
  return (
    <ul aria-label={t.label} className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-sm">
      {items.map((item) => (
        <li
          key={item.name}
          className={clsx(
            "inline-flex items-center gap-1.5",
            item.warn ? "text-late" : "text-muted",
          )}
        >
          <Icon name={item.icon} />
          {item.name}{" "}
          <span className={clsx("font-semibold", !item.warn && "text-ink")}>{item.value}</span>
        </li>
      ))}
    </ul>
  );
}

/**
 * The only rendering of the seal. State only: the lists of the API give no date nor fingerprint.
 */
export function SealBadge({ lang = defaultLanguage }: { lang?: Language }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <Icon name="seal" />
      {words(lang).sealed}
    </span>
  );
}

/** Mandatory on every content without a source (R18, INV-8). */
export function Unsourced({ lang = defaultLanguage }: { lang?: Language }) {
  return (
    <span className="inline-block rounded-full border border-dashed border-late px-2 text-sm text-late">
      {words(lang).unsourced}
    </span>
  );
}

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
