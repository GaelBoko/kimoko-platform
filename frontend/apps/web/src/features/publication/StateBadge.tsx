// State of a publication request: an icon and its words, never its code. Specific to these
// screens: `ContentBadges` speaks of a content (status, origin, validation), not of a request.
import { useTranslation } from "react-i18next";

import { STATES } from "./constants";

const GOOD = ["ready", "published"];
const WARN = ["needs_correction", "rejected", "suspended"];

function Icon({ state }: { state: string }) {
  const path = GOOD.includes(state)
    ? "m5 12 5 5 9-10"
    : WARN.includes(state)
      ? "M12 4 21 20H3zM12 10v4M12 17v.5"
      : state === "authorized" || state === "checking"
        ? "M12 4a8 8 0 1 0 .01 0zM12 8v4l3 2"
        : "M6 3h9l4 4v14H6zM15 3v4h4";
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="pub-icon">
      <path d={path} />
    </svg>
  );
}

export function StateBadge({ state }: { state: string }) {
  const { t } = useTranslation();
  if (!(STATES as readonly string[]).includes(state)) return null;
  const tone = GOOD.includes(state)
    ? " pub-state-good"
    : WARN.includes(state)
      ? " pub-state-warn"
      : "";
  return (
    <span className={`pub-state${tone}`}>
      <Icon state={state} />
      {t(`publication.states.${state}`)}
    </span>
  );
}
