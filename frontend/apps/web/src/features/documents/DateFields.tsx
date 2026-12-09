import { useId } from "react";
import { useTranslation } from "react-i18next";

import { type DateValues, PERIOD_PATTERN, type Precision, PRECISIONS } from "./pageDate";

const INPUT_TYPE = { day: "date", month: "month", year: "text", decade: "text" } as const;

export function DateFields({
  values,
  onChange,
}: {
  values: DateValues;
  onChange: (values: DateValues) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const { precision } = values;
  const period = (name: "start" | "end") =>
    precision !== "undated" && (
      <p className="field">
        <label htmlFor={`${id}-${name}`}>{t(`pages.date.${name}`)}</label>
        <input
          id={`${id}-${name}`}
          type={INPUT_TYPE[precision]}
          inputMode={INPUT_TYPE[precision] === "text" ? "numeric" : undefined}
          pattern={PERIOD_PATTERN[precision]}
          required={name === "start"}
          aria-describedby={`${id}-hint`}
          value={values[name]}
          onChange={(event) => onChange({ ...values, [name]: event.target.value })}
        />
      </p>
    );
  return (
    <>
      <p className="field">
        <label htmlFor={`${id}-precision`}>{t("pages.date.precision")}</label>
        <select
          id={`${id}-precision`}
          value={precision}
          onChange={(event) =>
            onChange({ precision: event.target.value as Precision, start: "", end: "" })
          }
        >
          {PRECISIONS.map((value) => (
            <option key={value} value={value}>
              {t(`pages.date.precisions.${value}`)}
            </option>
          ))}
        </select>
      </p>
      {period("start")}
      {period("end")}
      {precision !== "undated" && (
        <p id={`${id}-hint`} className="muted">
          {t(`pages.date.hints.${precision}`)}
        </p>
      )}
    </>
  );
}
