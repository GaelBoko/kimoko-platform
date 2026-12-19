// Page-by-page review of an import in `awaiting_review`: a grid of thumbnails, the metadata of
// the page picked, then accept or reject. Both are irreversible (INV-1: accepted pages are
// archived one by one): they are offered with the network only, and confirmed first.
import { Button } from "@kimoko/ui";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useIdempotencyKey } from "../../api/idempotency";
import { ConfirmDialog } from "../documents/ConfirmDialog";
import type { Confirmation } from "../documents/ConfirmDialog";
import {
  ImportError,
  importRequestErrorKey,
  useAcceptImport,
  useRejectImport,
  useSavePage,
} from "./imports";
import type { ImportPage } from "./model";
import { PageForm } from "./PageForm";
import { Thumbnail } from "./Thumbnail";
import { useOnline } from "./useOnline";

export function ImportReview({ importId, pages }: { importId: string; pages: ImportPage[] }) {
  const { t } = useTranslation();
  const online = useOnline();
  const [picked, setPicked] = useState(pages[0]?.index ?? null);
  const [asked, setAsked] = useState<Confirmation | null>(null);
  const [unsourced, setUnsourced] = useState(false);
  const accept = useAcceptImport(importId);
  const reject = useRejectImport(importId);
  const save = useSavePage(importId);
  const acceptKey = useIdempotencyKey();
  const rejectKey = useIdempotencyKey();
  const current = pages.find((candidate) => candidate.index === picked);
  const reviewed = pages.filter((candidate) => candidate.reviewed).length;
  const busy = accept.isPending || reject.isPending;

  const refusal = accept.error ?? reject.error;
  const refusedPages = refusal instanceof ImportError ? refusal.pages : [];

  // `aria-disabled` keeps the focus on the button; the guard ignores the click.
  const irreversible = (name: "accept" | "reject", run: () => void) => () => {
    if (!online || busy || (name === "accept" && pages.length === 0)) return;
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
                <Thumbnail importId={importId} fileId={page.preview_file_id} />
                <span>
                  {t("imports.review.page", { index: page.index })}
                  <small>{t(page.reviewed ? "imports.review.done" : "imports.review.todo")}</small>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {current !== undefined && (
        // A new version of the page (its `etag`) starts the form again from the server.
        <PageForm
          key={`${current.index}-${current.etag}`}
          page={current}
          pending={save.isPending}
          error={save.error}
          onSave={(request) => save.mutate(request)}
        />
      )}
      {!online && (
        <p role="status" className="import-offline">
          {t("imports.offline")}
        </p>
      )}
      {refusal !== null && (
        <div role="alert" className="import-refusal">
          <p>{t(importRequestErrorKey(refusal))}</p>
          {refusedPages.length > 0 && (
            <p>{t("imports.requestErrors.pages", { pages: refusedPages.join(", ") })}</p>
          )}
        </div>
      )}
      <p className="import-check">
        <input
          id="import-unsourced"
          type="checkbox"
          checked={unsourced}
          onChange={(event) => {
            setUnsourced(event.target.checked);
            // Another body is another intent: the same key would be refused (409).
            acceptKey.renew();
          }}
        />
        <label htmlFor="import-unsourced">{t("imports.accept.unsourced")}</label>
      </p>
      <div className="import-actions">
        <Button
          aria-disabled={!online || busy}
          onClick={irreversible("reject", () => reject.mutate(rejectKey.key))}
        >
          {t("imports.reject.open")}
        </Button>
        <Button
          variant="primary"
          aria-disabled={!online || busy || pages.length === 0}
          onClick={irreversible("accept", () => accept.mutate({ key: acceptKey.key, unsourced }))}
        >
          {t("imports.accept.open")}
        </Button>
      </div>
      <ConfirmDialog request={asked} onClose={() => setAsked(null)} />
    </div>
  );
}
