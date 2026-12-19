// What an import is doing, by `import_state`. No page to review here: see ImportReview.
import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { importErrorKey } from "./importErrors";
import { type ImportRecord, WORKING_STATES } from "./model";

export function ImportStatus({ job }: { job: ImportRecord }) {
  const { t } = useTranslation();
  const { state } = job;
  if (state === "awaiting_review") return null;
  const counted = state === "accepting" && job.page_count !== null;
  const text = counted
    ? t("imports.progress.accepting_counted", { done: job.archived_pages, total: job.page_count })
    : t(`imports.progress.${state}`);
  const document = (
    <p>
      <Link to="/documents/$documentId" params={{ documentId: job.document_id }}>
        {t("imports.toDocument")}
      </Link>
    </p>
  );
  if (state === "failed") {
    return (
      <div role="alert" className="import-status">
        <p>
          <b>{t("imports.progress.failed")}</b> {t(importErrorKey(job.error_code))}
        </p>
        <p className="muted">{t("imports.retryHint")}</p>
        {document}
      </div>
    );
  }
  return (
    <div role="status" className="import-status">
      <p>{text}</p>
      {WORKING_STATES.has(state) && (
        // Indeterminate on purpose: a conversion may last up to 300 s without any measure.
        <progress className="import-progress" aria-label={text} />
      )}
      {(state === "accepted" || state === "rejected") && document}
    </div>
  );
}
