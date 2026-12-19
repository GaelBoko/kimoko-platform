// Metadata of one page in review: title, date, sensitivity, "reviewed". Nothing is archived here.
// A change unmarks the page (H-39), so it is marked again only by saving with the box ticked.
import { Button } from "@kimoko/ui";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateFields } from "../documents/DateFields";
import { dateValues, type DateValues, pageDate, type PageDate } from "../documents/pageDate";
import { ImportError, importRequestErrorKey, type PagePatch } from "./imports";
import type { ImportPage, Sensitivity } from "./model";

// `sacred` is never imported: it is refused by the server (INV-12).
const SENSITIVITIES: Sensitivity[] = [
  "none",
  "personal_data",
  "identifiable_person",
  "community_knowledge",
  "restricted",
];

export interface PageSave {
  index: number;
  etag: string;
  /** Null when only the "reviewed" mark is asked. */
  patch: PagePatch | null;
  review: boolean;
}

function dateOf(page: ImportPage): PageDate {
  return {
    precision: page.date_precision as PageDate["precision"],
    start: page.date_start,
    end: page.date_end,
  };
}

export function PageForm({
  page,
  pending,
  error,
  onSave,
}: {
  page: ImportPage;
  pending: boolean;
  error: unknown;
  onSave: (save: PageSave) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [title, setTitle] = useState(page.title);
  const [date, setDate] = useState<DateValues>(() => dateValues(dateOf(page)));
  const [sensitivity, setSensitivity] = useState(page.sensitivity as Sensitivity);
  const [reviewed, setReviewed] = useState(page.reviewed);
  const [saved, setSaved] = useState(false);
  const initial = dateValues(dateOf(page));
  const dateChanged =
    date.precision !== initial.precision ||
    date.start !== initial.start ||
    date.end !== initial.end;
  const changed = {
    title: title.trim() !== page.title,
    date: dateChanged,
    sensitivity: sensitivity !== page.sensitivity,
  };
  const dirty = changed.title || changed.date || changed.sensitivity;

  const edit =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      setSaved(false);
      set(value);
      // The server unmarks a page that changes: the box says it as soon as the form does.
      setReviewed(false);
    };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (pending) return;
    const parsed = pageDate(date);
    if (parsed === null) return;
    const patch: PagePatch = {};
    if (changed.title) patch.title = title.trim();
    if (changed.date) patch.date = parsed;
    if (changed.sensitivity) patch.sensitivity = sensitivity;
    const review = reviewed && !page.reviewed;
    if (!dirty && !review) return;
    onSave({ index: page.index, etag: page.etag, patch: dirty ? patch : null, review });
    setSaved(true);
  };

  const conflict = error instanceof ImportError && error.code === "VERSION_CONFLICT";

  return (
    <form className="import-form stack" onSubmit={submit} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{t("imports.review.page", { index: page.index })}</h3>
      <p className="field">
        <label htmlFor={`${id}-name`}>{t("imports.review.title")}</label>
        <input
          id={`${id}-name`}
          type="text"
          maxLength={500}
          value={title}
          aria-describedby={page.title_is_default && !changed.title ? `${id}-default` : undefined}
          className={page.title_is_default && !changed.title ? "import-default" : undefined}
          onChange={(event) => edit(setTitle)(event.target.value)}
        />
        {page.title_is_default && !changed.title && (
          <span id={`${id}-default`} className="muted">
            {t("imports.review.titleDefault")}
          </span>
        )}
      </p>
      <DateFields values={date} onChange={edit(setDate)} />
      <p className="field">
        <label htmlFor={`${id}-sensitivity`}>{t("rights.sensitivity")}</label>
        <select
          id={`${id}-sensitivity`}
          value={sensitivity}
          onChange={(event) => edit(setSensitivity)(event.target.value as Sensitivity)}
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
          // Already marked and untouched: nothing to undo (there is no way to unmark).
          aria-disabled={page.reviewed && !dirty}
          onChange={(event) => {
            if (page.reviewed && !dirty) return;
            setSaved(false);
            setReviewed(event.target.checked);
          }}
        />
        <label htmlFor={`${id}-reviewed`}>{t("imports.review.reviewed")}</label>
      </p>
      {error !== null && error !== undefined && (
        <p role="alert">{t(importRequestErrorKey(error))}</p>
      )}
      <p>
        <Button type="submit" aria-disabled={pending}>
          {t("imports.review.save")}
        </Button>
        {saved && !pending && error === null && (
          <span role="status" className="import-saved">
            {t("imports.review.saved")}
          </span>
        )}
        {conflict && <span className="muted">{t("imports.review.conflict")}</span>}
      </p>
    </form>
  );
}
