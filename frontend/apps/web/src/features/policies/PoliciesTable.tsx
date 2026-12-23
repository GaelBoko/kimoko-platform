// Check rules as a table (wider than 40rem; the cards take over below): one group of rows per
// family, the form opened in a row of its own under the rule. The table scrolls sideways in its
// own region when it cannot fit, reachable with the keyboard.
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { Policy } from "./policies";

/** A rule as the screen words it. */
export interface RuleView {
  policy: Policy;
  name: string;
  rejects: boolean;
  severity: string;
  state: string;
  origin: string;
  threshold: string;
}

export interface FamilyView {
  family: string;
  label: string;
  rules: RuleView[];
}

export interface ListProps {
  families: FamilyView[];
  /** "Modifier" of the rule; null when it cannot be changed. */
  controls: (rule: RuleView) => ReactNode;
  /** The form of the rule when it is the one being changed, else null. */
  form: (rule: RuleView) => ReactNode;
}

const COLUMNS = ["rule", "severity", "state", "origin", "threshold"];

export function PoliciesTable({ families, controls, form }: ListProps) {
  const { t } = useTranslation();
  const caption = t("policies.caption");
  return (
    <div
      className="pub-checks-table"
      role="region"
      aria-label={caption}
      // The table may overflow between 40rem and about 50rem; a scrolling region must be
      // reachable with the keyboard (axe scrollable-region-focusable).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
    >
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {COLUMNS.map((column) => (
              <th key={column} scope="col">
                {t(`policies.col.${column}`)}
              </th>
            ))}
            <th scope="col">
              <span className="sr-only">{t("policies.col.actions")}</span>
            </th>
          </tr>
        </thead>
        {families.map(({ family, label, rules }) => (
          <tbody key={family}>
            <tr className="pol-family">
              <th scope="rowgroup" colSpan={6}>
                {label}
              </th>
            </tr>
            {rules.map((rule) => {
              const opened = form(rule);
              return [
                <tr key={rule.policy.code}>
                  <th scope="row">{rule.name}</th>
                  <td>
                    {rule.severity}
                    {/* Out of the row header, so that it does not lengthen the rule's name. */}
                    {rule.rejects && <span className="muted block">{t("policies.rejects")}</span>}
                  </td>
                  <td>{rule.state}</td>
                  <td>{rule.origin}</td>
                  <td>{rule.threshold}</td>
                  <td>{controls(rule)}</td>
                </tr>,
                opened !== null && (
                  <tr key={`${rule.policy.code}-edit`} className="pol-edit">
                    <td colSpan={6}>{opened}</td>
                  </tr>
                ),
              ];
            })}
          </tbody>
        ))}
      </table>
    </div>
  );
}
