// The seal of an archived page and how to cite it: shown once archiving succeeds, then each
// time the page is read.
import type { components } from "@kimoko/api-private";
import { Citation } from "@kimoko/ui";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { dateFormat } from "../../dateFormat";

export function SealRecord({
  seal,
  citation,
  heading: Heading,
}: {
  seal: components["schemas"]["SealOut"];
  citation: components["schemas"]["CitationOut"];
  /** Follows the title above: of the page, or of the dialog. */
  heading: "h2" | "h3";
}) {
  const { t, i18n } = useTranslation();
  const [fullHash, setFullHash] = useState(false);
  return (
    <>
      <div className="archive-part">
        <Heading>{t("archiveDialog.seal")}</Heading>
        <dl className="archive-facts">
          <dt>{t("archiveDialog.archivedAt")}</dt>
          <dd>
            {dateFormat(i18n.language, { dateStyle: "short", timeStyle: "short" }).format(
              new Date(seal.archived_at),
            )}
          </dd>
          <dt>{t("archiveDialog.archivedBy")}</dt>
          <dd>{seal.archived_by.display_name}</dd>
          <dt>{t("archiveDialog.fingerprint")}</dt>
          <dd>
            <code>{fullHash ? seal.sealed_hash : `${seal.sealed_hash_short}…`}</code>{" "}
            <button
              type="button"
              className="link-button"
              aria-expanded={fullHash}
              onClick={() => setFullHash(!fullHash)}
            >
              {t(fullHash ? "archiveDialog.hideHash" : "archiveDialog.showHash")}
            </button>
          </dd>
        </dl>
      </div>
      <div className="archive-part">
        <Heading>{t("archiveDialog.cite")}</Heading>
        <Citation identifier={citation.text} />
      </div>
    </>
  );
}
