// Page-by-page review of an import in `awaiting_review`: a grid of thumbnails, the metadata of
// the page picked, then accept or reject. Both are irreversible (INV-1: accepted pages are
// archived one by one): they are offered with the network only, and confirmed first.
import { Button } from "@kimoko/ui";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "../documents/ConfirmDialog";
import type { Confirmation } from "../documents/ConfirmDialog";
import type { ReviewPage, ReviewPatch } from "./model";
import { PageForm } from "./PageForm";
import { useOnline } from "./useOnline";

export function ImportReview({
  pages,
  onSavePage,
  onAccept,
  onReject,
}: {
  pages: ReviewPage[];
  onSavePage: (index: number, patch: ReviewPatch) => void;
  onAccept: () => void;
  onReject: () => void;
}) {
  const { t } = useTranslation();
  const online = useOnline();
  const [picked, setPicked] = useState(pages[0]?.index ?? null);
  const [asked, setAsked] = useState<Confirmation | null>(null);
  const current = pages.find((candidate) => candidate.index === picked);
  const reviewed = pages.filter((candidate) => candidate.reviewed).length;

  // `aria-disabled` keeps the focus on the button; the guard ignores the click.
  const irreversible = (name: "accept" | "reject", run: () => void) => () => {
    if (!online || (name === "accept" && pages.length === 0)) return;
    setAsked({
      title: t(`imports.${name}.title`),
      text: t(`imports.${name}.text`),
      action: t(`imports.${name}.confirm`),
      onConfirm: run,
    });
  };

  return (
    <div className="import-review">
      <h2>{t("imports.review.heading")}</h2>
      <p className="muted">
        {t("imports.review.summary", { count: reviewed, total: pages.length })}
      </p>
      {pages.length === 0 ? (
        <p className="register-empty">{t("imports.review.empty")}</p>
      ) : (
        <ul className="import-grid" aria-label={t("imports.review.grid")}>
          {pages.map((page) => (
            <li key={page.index}>
              <button
                type="button"
                aria-pressed={page.index === picked}
                onClick={() => setPicked(page.index)}
              >
                {page.thumbnailUrl === null ? (
                  <span className="import-thumb-none" aria-hidden="true" />
                ) : (
                  <img src={page.thumbnailUrl} alt="" loading="lazy" width={120} height={160} />
                )}
                <span>
                  {t("imports.review.page", { index: page.index })}
                  <small>{t(page.reviewed ? "imports.review.done" : "imports.review.todo")}</small>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {current !== undefined && <PageForm key={current.index} page={current} onSave={onSavePage} />}
      {!online && (
        <p role="status" className="import-offline">
          {t("imports.offline")}
        </p>
      )}
      <div className="import-actions">
        <Button aria-disabled={!online} onClick={irreversible("reject", onReject)}>
          {t("imports.reject.open")}
        </Button>
        <Button
          variant="primary"
          aria-disabled={!online || pages.length === 0}
          onClick={irreversible("accept", onAccept)}
        >
          {t("imports.accept.open")}
        </Button>
      </div>
      <ConfirmDialog request={asked} onClose={() => setAsked(null)} />
    </div>
  );
}
