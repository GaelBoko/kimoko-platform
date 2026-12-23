// Check rules as cards (narrower than 40rem): a heading per family, a card per rule in the
// same order as the table, the form opened inside the card.
import { useId } from "react";
import { useTranslation } from "react-i18next";

import type { ListProps } from "./PoliciesTable";

export function PoliciesCards({ families, controls, form }: ListProps) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <div className="pub-checks-cards pol-cards">
      {families.map(({ family, label, rules }) => (
        <section key={family} aria-labelledby={`${id}-${family}`}>
          <h2 id={`${id}-${family}`}>{label}</h2>
          <ul aria-labelledby={`${id}-${family}`}>
            {rules.map((rule) => (
              <li key={rule.policy.code}>
                <h3>{rule.name}</h3>
                {rule.rejects && <p className="muted">{t("policies.rejects")}</p>}
                <p className="muted">
                  {rule.severity} · {rule.state}
                </p>
                <p>{rule.origin}</p>
                <p>{t("policies.threshold.card", { value: rule.threshold })}</p>
                {controls(rule)}
                {form(rule)}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
