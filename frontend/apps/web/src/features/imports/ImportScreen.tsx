// "Importer un fichier" (P4, E7.4): follows an import from its conversion to its acceptance.
// Presentational until E7.3: the job and the actions are given, no request is made here.
import { useTranslation } from "react-i18next";

import { ScreenTitle } from "../session/ScreenTitle";
import { ImportReview } from "./ImportReview";
import { ImportStatus } from "./ImportStatus";
import type { ImportView, ReviewPatch } from "./model";

export function ImportScreen({
  job,
  onSavePage,
  onAccept,
  onReject,
}: {
  job: ImportView;
  onSavePage: (index: number, patch: ReviewPatch) => void;
  onAccept: () => void;
  onReject: () => void;
}) {
  const { t } = useTranslation();
  return (
    <section className="register-screen" aria-labelledby="import-title">
      <ScreenTitle id="import-title" title={t("imports.title")} />
      <ImportStatus job={job} />
      {job.state === "awaiting_review" && (
        <ImportReview
          pages={job.pages}
          onSavePage={onSavePage}
          onAccept={onAccept}
          onReject={onReject}
        />
      )}
    </section>
  );
}
