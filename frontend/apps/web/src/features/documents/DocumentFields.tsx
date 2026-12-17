// Fields shared by the creation and the modification of a document (API_SPECIFICATION.md §8.2).
import type { components } from "@kimoko/api-private";
import { useId } from "react";
import { useTranslation } from "react-i18next";

export type Visibility = components["schemas"]["DocumentOut"]["internal_visibility"];

export interface DocumentValues {
  title: string;
  description: string;
  category: string;
  doc_type: string;
  language: string;
  internal_visibility: Visibility;
}

export const EMPTY_DOCUMENT: DocumentValues = {
  title: "",
  description: "",
  category: "",
  doc_type: "",
  language: "fr",
  internal_visibility: "org",
};

/** Body fields: an optional text left empty is sent as `null`. */
export function documentBody(values: DocumentValues) {
  return {
    title: values.title.trim(),
    description: values.description.trim() || null,
    category: values.category.trim() || null,
    doc_type: values.doc_type.trim() || null,
    language: values.language.trim(),
    internal_visibility: values.internal_visibility,
  };
}

interface DocumentFieldsProps {
  values: DocumentValues;
  onChange: (values: DocumentValues) => void;
  /** A sealed document only accepts a change of internal visibility (DB-23). */
  sealed?: boolean;
}

export function DocumentFields({ values, onChange, sealed = false }: DocumentFieldsProps) {
  const { t } = useTranslation();
  const id = useId();
  const set = (change: Partial<DocumentValues>) => onChange({ ...values, ...change });
  const text = (name: "title" | "category" | "doc_type" | "language", maxLength: number) => (
    <p className={name === "title" ? "field field-wide" : "field"}>
      <label htmlFor={`${id}-${name}`}>{t(`documents.fields.${name}`)}</label>
      <input
        id={`${id}-${name}`}
        value={values[name]}
        maxLength={maxLength}
        required={name === "title" || name === "language"}
        disabled={sealed}
        onChange={(event) => set({ [name]: event.target.value })}
      />
    </p>
  );
  return (
    <>
      {text("title", 500)}
      <p className="field field-wide">
        <label htmlFor={`${id}-description`}>{t("documents.fields.description")}</label>
        <textarea
          id={`${id}-description`}
          value={values.description}
          maxLength={4000}
          rows={3}
          disabled={sealed}
          onChange={(event) => set({ description: event.target.value })}
        />
      </p>
      {text("category", 4000)}
      {text("doc_type", 4000)}
      {text("language", 35)}
      <fieldset>
        <legend>{t("documents.fields.internal_visibility")}</legend>
        {(["org", "restricted"] as const).map((visibility) => (
          <label key={visibility}>
            <input
              type="radio"
              name={`${id}-visibility`}
              checked={values.internal_visibility === visibility}
              onChange={() => set({ internal_visibility: visibility })}
            />
            {t(`documents.visibility.${visibility}`)}
          </label>
        ))}
      </fieldset>
    </>
  );
}
