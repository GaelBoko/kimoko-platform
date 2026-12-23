// Outcome of a check, in words with an icon (never the colour alone). Only `passed` wears the
// colour of success (INV-11); a doubt lifted has its own icon, in ink, not that of success.
import { useTranslation } from "react-i18next";

import type { DisplayOutcome } from "./checks";

const TONE: Record<DisplayOutcome, string> = {
  passed: "ok",
  failed: "late",
  uncertain: "late",
  error: "late",
  unknown: "late",
  skipped: "muted",
  lifted: "lifted",
};

const ICON: Record<DisplayOutcome, string> = {
  passed: "m5 12 5 5 9-10",
  failed: "M6 6l12 12M18 6 6 18",
  uncertain: "M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17v.5",
  error: "M12 4 21 20H3zM12 10v4M12 17v.5",
  unknown: "M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17v.5",
  skipped: "M5 12h14",
  lifted: "M5 19h14M7 15l3-9 7 7-9 3z",
};

export function OutcomeBadge({ outcome }: { outcome: DisplayOutcome }) {
  const { t } = useTranslation();
  return (
    <span className={`pub-outcome pub-outcome-${TONE[outcome]}`}>
      <svg aria-hidden="true" viewBox="0 0 24 24" className="pub-icon">
        <path d={ICON[outcome]} />
      </svg>
      {t(`publication.checks.outcome.${outcome}`)}
    </span>
  );
}
