// Section 2, "Présentation sur le portail": what the public sees of the publication.
import { type ReactNode, type RefObject, useId } from "react";
import { useTranslation } from "react-i18next";

import { dateFormat } from "../../dateFormat";
import { DOWNLOAD_TERMS, LICENSES } from "./constants";
import { expiresToIso, type RequestForm } from "./mutations";

/** Words of a licence; a value outside the list is "another licence". */
export function useLicenseLabel() {
  const { t } = useTranslation();
  return (value: string) => {
    const known = LICENSES.find((license) => license.value === value);
    return known === undefined
      ? t("publication.options.licenseOther")
      : t(`publication.options.licenses.${known.key}`);
  };
}

function Field({
  id,
  label,
  required,
  optional,
  hint,
  error,
  children,
}: {
  id: string;
  label: string;
  required?: boolean;
  optional?: boolean;
  hint?: string;
  error: string | null;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <p className={error === null ? "field pub-field" : "field pub-field pub-field-error"}>
      <label htmlFor={id}>
        {label}
        {(required === true || optional === true) && (
          <span className={required ? "pub-req" : "muted"}>
            {" "}
            {t(required ? "publication.options.required" : "publication.options.optional")}
          </span>
        )}
      </label>
      {children}
      {hint !== undefined && (
        <span id={`${id}-hint`} className="muted">
          {hint}
        </span>
      )}
      {error !== null && (
        <span id={`${id}-error`} className="pub-error">
          {error}
        </span>
      )}
    </p>
  );
}

export function DownloadField({
  id,
  value,
  fieldRef,
  onChange,
}: {
  id: string;
  value: string;
  fieldRef?: RefObject<HTMLSelectElement>;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <Field id={id} label={t("publication.options.download.label")} error={null}>
      <select
        ref={fieldRef}
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {DOWNLOAD_TERMS.map((terms) => (
          <option key={terms} value={terms}>
            {t(`publication.options.download.${terms}`)}
          </option>
        ))}
      </select>
    </Field>
  );
}

export function ExpiresField({
  id,
  value,
  error,
  fieldRef,
  onChange,
}: {
  id: string;
  value: string;
  error: string | null;
  fieldRef?: RefObject<HTMLInputElement>;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <Field
      id={id}
      label={t("publication.options.expires")}
      optional
      hint={t("publication.options.expiresHelp")}
      error={error}
    >
      <input
        ref={fieldRef}
        id={id}
        type="date"
        // Four digits for the year, as the API reads it.
        max="9999-12-31"
        value={value}
        aria-invalid={error !== null || undefined}
        aria-describedby={error === null ? `${id}-hint` : `${id}-hint ${id}-error`}
        onChange={(event) => onChange(event.target.value)}
      />
    </Field>
  );
}

export function OptionsSection({
  form,
  editable,
  error,
  licenseRef,
  onChange,
}: {
  form: RequestForm;
  editable: boolean;
  /** The field a refusal named, with its message key. */
  error: { field: string; key: string } | null;
  licenseRef: RefObject<HTMLSelectElement>;
  onChange: (change: Partial<RequestForm>) => void;
}) {
  const { t, i18n } = useTranslation();
  const id = useId();
  const licenseLabel = useLicenseLabel();
  const message = (field: string) => (error?.field === field ? t(error.key) : null);
  const describe = (field: string, hint: boolean) =>
    [hint && `${id}-${field}-hint`, error?.field === field && `${id}-${field}-error`]
      .filter(Boolean)
      .join(" ") || undefined;
  const invalid = (field: string) => error?.field === field || undefined;

  if (!editable) {
    return (
      <section className="pub-sec" aria-labelledby={`${id}-title`}>
        <span className="pub-folio" aria-hidden="true">
          2
        </span>
        <div>
          <h2 id={`${id}-title`}>{t("publication.options.title")}</h2>
          <dl className="archive-facts">
            <dt>{t("publication.options.publicTitle")}</dt>
            <dd>{form.publicTitle}</dd>
            {form.description !== "" && (
              <>
                <dt>{t("publication.options.description")}</dt>
                <dd>{form.description}</dd>
              </>
            )}
            <dt>{t("publication.options.license")}</dt>
            <dd>
              {form.license === ""
                ? t("publication.options.licenseNone")
                : licenseLabel(form.license)}
            </dd>
            <dt>{t("publication.options.download.label")}</dt>
            <dd>{t(`publication.options.download.${form.download}`)}</dd>
            {form.expires !== "" && (
              <>
                <dt>{t("publication.options.expires")}</dt>
                <dd>
                  {dateFormat(i18n.language, { dateStyle: "long" }).format(
                    new Date(expiresToIso(form.expires) ?? ""),
                  )}
                </dd>
              </>
            )}
          </dl>
        </div>
      </section>
    );
  }

  return (
    <section className="pub-sec" aria-labelledby={`${id}-title`}>
      <span className="pub-folio" aria-hidden="true">
        2
      </span>
      <div>
        <h2 id={`${id}-title`}>{t("publication.options.title")}</h2>
        <Field
          id={`${id}-public_title`}
          label={t("publication.options.publicTitle")}
          required
          hint={t("publication.options.publicTitleHelp")}
          error={message("public_title")}
        >
          <input
            id={`${id}-public_title`}
            type="text"
            value={form.publicTitle}
            aria-invalid={invalid("public_title")}
            aria-describedby={describe("public_title", true)}
            onChange={(event) => onChange({ publicTitle: event.target.value })}
          />
        </Field>
        <Field
          id={`${id}-public_description`}
          label={t("publication.options.description")}
          optional
          error={message("public_description")}
        >
          <textarea
            id={`${id}-public_description`}
            rows={3}
            value={form.description}
            aria-invalid={invalid("public_description")}
            aria-describedby={describe("public_description", false)}
            onChange={(event) => onChange({ description: event.target.value })}
          />
        </Field>
        <Field
          id={`${id}-license`}
          label={t("publication.options.license")}
          required
          error={message("license")}
        >
          <select
            ref={licenseRef}
            id={`${id}-license`}
            value={form.license}
            aria-invalid={invalid("license")}
            aria-describedby={describe("license", false)}
            onChange={(event) => onChange({ license: event.target.value })}
          >
            <option value="">{t("publication.options.licensePlaceholder")}</option>
            {LICENSES.map((license) => (
              <option key={license.value} value={license.value}>
                {t(`publication.options.licenses.${license.key}`)}
              </option>
            ))}
            {form.license !== "" && !LICENSES.some((l) => l.value === form.license) && (
              <option value={form.license}>{t("publication.options.licenseOther")}</option>
            )}
          </select>
        </Field>
        <DownloadField
          id={`${id}-download`}
          value={form.download}
          onChange={(download) => onChange({ download })}
        />
        <ExpiresField
          id={`${id}-expires_at`}
          value={form.expires}
          error={message("expires_at")}
          onChange={(expires) => onChange({ expires })}
        />
      </div>
    </section>
  );
}
