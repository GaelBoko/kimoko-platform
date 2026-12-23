// One block of an opened page: a box, or the reason it is never published (no box, no excerpt).
import { Unsourced } from "@kimoko/ui";
import { useTranslation } from "react-i18next";

import { FORCED_OUT } from "./constants";
import type { Block } from "./queries";

const EXCERPT = 80;

export function BlockScopeRow({
  block,
  folio,
  included,
  onToggle,
}: {
  block: Block;
  folio: string;
  included: boolean;
  onToggle: (include: boolean) => void;
}) {
  const { t } = useTranslation();
  const heading = t("blocks.heading", {
    number: block.position,
    type: t(`blocks.types.${block.type}`),
  });
  const forced = FORCED_OUT.includes(block.sensitivity);
  const text = block.text_plain ?? block.caption ?? "";
  return (
    <li className="pub-block">
      <span className="pub-fol" aria-hidden="true">
        {folio}
      </span>
      <div className="pub-row">
        {forced ? (
          <>
            <span className="pub-lock">
              <svg aria-hidden="true" viewBox="0 0 24 24" className="pub-icon">
                <path d="M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3" />
              </svg>
              {heading} · {t(`publication.scope.${block.sensitivity}`)}
            </span>
            <span className="muted">{t("publication.scope.forcedOut")}</span>
          </>
        ) : (
          <>
            <label>
              <input
                type="checkbox"
                checked={included}
                onChange={(event) => onToggle(event.target.checked)}
              />
              <span>
                {heading}
                {text !== "" && (
                  <span className="muted" lang={block.language}>
                    {" "}
                    {text.length > EXCERPT ? `${text.slice(0, EXCERPT)}…` : text}
                  </span>
                )}
              </span>
            </label>
            {block.unsourced && <Unsourced />}
          </>
        )}
      </div>
    </li>
  );
}
