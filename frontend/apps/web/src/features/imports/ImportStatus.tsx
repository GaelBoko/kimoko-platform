// What an import is doing, by `import_state`. No page to review here: see ImportReview.
import { useTranslation } from "react-i18next";

import { importErrorKey } from "./importErrors";
import type { ImportView } from "./model";

const WORKING = new Set(["uploaded", "scanning", "converting", "accepting"]);

export function ImportStatus({ job }: { job: ImportView }) {
  const { t } = useTranslation();
  const { state } = job;
  if (state === "awaiting_review") return null;
  const counted = state === "accepting" && job.archived !== undefined && job.total !== undefined;
  const text = counted
    ? t("imports.progress.accepting_counted", { done: job.archived, total: job.total })
    : t(`imports.progress.${state}`);
  if (state === "failed") {
    return (
      <div role="alert" className="import-status">
        <p>
          <b>{t("imports.progress.failed")}</b> {t(importErrorKey(job.errorCode))}
        </p>
        <p className="muted">{t("imports.retryHint")}</p>
      </div>
    );
  }
  return (
    <div role="status" className="import-status">
      <p>{text}</p>
      {WORKING.has(state) && (
        // Indeterminate on purpose: a conversion may last up to 300 s without any measure.
        <progress className="import-progress" aria-label={text} />
      )}
    </div>
  );
}
