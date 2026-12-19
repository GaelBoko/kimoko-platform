// "Importer un fichier" (P4, E7.4): follows an import from its conversion to its acceptance.
// It reads the import (polled every 2 s while the server works) and its pages once they exist.
import { useTranslation } from "react-i18next";

import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { importRequestErrorKey, useImportPages, useImportRecord } from "./imports";
import { ImportReview } from "./ImportReview";
import { ImportStatus } from "./ImportStatus";

export function ImportScreen({ importId }: { importId: string }) {
  const { t } = useTranslation();
  const record = useImportRecord(importId);
  const job = record.data;
  const reviewing = job?.state === "awaiting_review";
  const pages = useImportPages(importId, reviewing);

  return (
    <section className="register-screen" aria-labelledby="import-title">
      <ScreenTitle id="import-title" title={t("imports.title")} />
      {record.isPending && <p role="status">{t("auth.loading")}</p>}
      {record.isError && (
        <LoadError
          error={record.error}
          messageKey={importRequestErrorKey(record.error)}
          onRetry={() => void record.refetch()}
        />
      )}
      {job !== undefined && <ImportStatus job={job} />}
      {job !== undefined && reviewing && pages.isError && (
        <LoadError
          error={pages.error}
          messageKey={importRequestErrorKey(pages.error)}
          onRetry={() => void pages.refetch()}
        />
      )}
      {job !== undefined && reviewing && pages.data !== undefined && (
        <ImportReview importId={importId} pages={pages.data} />
      )}
    </section>
  );
}
