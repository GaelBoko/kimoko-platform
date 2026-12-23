// Section 3, the declaration of responsibility: the server's text, word for word, in its version
// (spec §A.1), then the actions of the request.
import type { ReactNode, RefObject } from "react";
import { useId } from "react";
import { useTranslation } from "react-i18next";

import { DECLARATION_VERSION } from "./constants";

export function DeclarationSection({
  declared,
  changed,
  boxRef,
  onDeclared,
  children,
}: {
  declared: boolean;
  /** The server refused it: a newer version is in force (`DECLARATION_REQUIRED`). */
  changed: boolean;
  boxRef: RefObject<HTMLInputElement>;
  onDeclared: (declared: boolean) => void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <section className="pub-sec" aria-labelledby={`${id}-title`}>
      <span className="pub-folio" aria-hidden="true">
        3
      </span>
      <div>
        <h2 id={`${id}-title`}>{t("publication.declaration.title")}</h2>
        <div className="pub-decl">
          <p className="muted">
            {t("publication.declaration.version", { version: DECLARATION_VERSION })} ·{" "}
            {t("publication.declaration.draftNotice")}
          </p>
          <p id={`${id}-text`}>{t(`publication.declaration.${DECLARATION_VERSION}`)}</p>
        </div>
        <label className="pub-check pub-accept">
          <input
            ref={boxRef}
            type="checkbox"
            checked={declared}
            aria-describedby={changed ? `${id}-changed` : `${id}-text`}
            aria-invalid={changed || undefined}
            onChange={(event) => onDeclared(event.target.checked)}
          />
          {t("publication.declaration.accept")}
        </label>
        {changed && (
          <p id={`${id}-changed`} className="pub-error">
            {t("publication.declaration.changed")}
          </p>
        )}
        {children}
      </div>
    </section>
  );
}
