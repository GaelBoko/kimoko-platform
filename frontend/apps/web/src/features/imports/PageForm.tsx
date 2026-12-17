// Metadata of one page in review: title, date, sensitivity, "reviewed". Nothing is archived here.
import { Button } from "@kimoko/ui";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateFields } from "../documents/DateFields";
import { dateValues, type DateValues, pageDate } from "../documents/pageDate";
import { type ReviewPage, type ReviewPatch, type Sensitivity } from "./model";

const SENSITIVITIES: Sensitivity[] = [
  "none",
  "personal_data",
  "identifiable_person",
  "community_knowledge",
  "restricted",
  "sacred",
];

export function PageForm({
  page,
  onSave,
}: {
  page: ReviewPage;
  onSave: (index: number, patch: ReviewPatch) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [title, setTitle] = useState(page.title);
  const [date, setDate] = useState<DateValues>(() => dateValues(page.date));
  const [sensitivity, setSensitivity] = useState(page.sensitivity);
  const [reviewed, setReviewed] = useState(page.reviewed);
  const [saved, setSaved] = useState(false);
  const change =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      setSaved(false);
      set(value);
    };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const parsed = pageDate(date);
    if (parsed === null) return;
    onSave(page.index, { title: title.trim(), date: parsed, sensitivity, reviewed });
    setSaved(true);
  };

  return (
    <form className="import-form stack" onSubmit={submit} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{t("imports.review.page", { index: page.index })}</h3>
      <p className="field">
        <label htmlFor={`${id}-name`}>{t("imports.review.title")}</label>
        <input
          id={`${id}-name`}
          type="text"
          maxLength={300}
          value={title}
          onChange={(event) => change(setTitle)(event.target.value)}
        />
      </p>
      <DateFields values={date} onChange={change(setDate)} />
      <p className="field">
        <label htmlFor={`${id}-sensitivity`}>{t("rights.sensitivity")}</label>
        <select
          id={`${id}-sensitivity`}
          value={sensitivity}
          onChange={(event) => change(setSensitivity)(event.target.value as Sensitivity)}
        >
          {SENSITIVITIES.map((value) => (
            <option key={value} value={value}>
              {t(`rights.sensitivities.${value}`)}
            </option>
          ))}
        </select>
      </p>
      <p className="import-check">
        <input
          id={`${id}-reviewed`}
          type="checkbox"
          checked={reviewed}
          onChange={(event) => change(setReviewed)(event.target.checked)}
        />
        <label htmlFor={`${id}-reviewed`}>{t("imports.review.reviewed")}</label>
      </p>
      <p>
        <Button type="submit">{t("imports.review.save")}</Button>
        {saved && (
          <span role="status" className="import-saved">
            {t("imports.review.saved")}
          </span>
        )}
      </p>
    </form>
  );
}
