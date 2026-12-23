// Section 1, "Ce qui sera publié": whole document or a selection. The summary and the warnings
// are the server's, from the last answer (it resolves the scope): nothing is counted here.
import { Button, Unsourced } from "@kimoko/ui";
import { memo, useId } from "react";
import { useTranslation } from "react-i18next";

import type { ArchivedPage, RequestRecord } from "./queries";
import { type ScopeDraft, type ScopeUpdate, setAll, switchMode } from "./scope";
import { ScopeTree } from "./ScopeTree";

function Summary({
  record,
  dirty,
  live,
}: {
  record: RequestRecord | undefined;
  dirty: boolean;
  /** Announced only while the scope can be edited: section 4 has the live region then (QA 5). */
  live: boolean;
}) {
  const { t } = useTranslation();
  const resolved = record?.resolved_scope ?? null;
  const warning = (code: string) => record?.warnings.find((w) => w.code === code)?.count ?? 0;
  const unsourced = warning("UNSOURCED_BLOCKS");
  const sensitive = warning("SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT");
  return (
    <>
      <p className="pub-sum" aria-live={live ? "polite" : undefined}>
        {resolved !== null && (
          <b>
            {t("publication.scope.summary", { count: resolved.pages.length })}
            {resolved.excluded_pages.length > 0 &&
              ` · ${t("publication.scope.summaryExcluded", { count: resolved.excluded_pages.length })}`}
          </b>
        )}
        {(resolved === null || dirty) && (
          <span className="muted"> {t("publication.scope.summaryPending")}</span>
        )}
      </p>
      {unsourced > 0 && (
        <p className="pub-note pub-note-warn">
          {t("publication.warnings.unsourced", { count: unsourced })} <Unsourced />
        </p>
      )}
      {sensitive > 0 && (
        <p className="pub-note">{t("publication.warnings.sensitive", { count: sensitive })}</p>
      )}
      {unsourced + sensitive > 0 && <p className="muted">{t("publication.warnings.help")}</p>}
    </>
  );
}

// Memoized with a stable `onChange`: typing a title does not draw the pages again.
export const ScopeSection = memo(function ScopeSection({
  draft,
  pages,
  record,
  editable,
  dirty,
  onChange,
}: {
  draft: ScopeDraft;
  pages: ArchivedPage[];
  record: RequestRecord | undefined;
  editable: boolean;
  dirty: boolean;
  onChange: (update: ScopeUpdate) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const ids = pages.map((page) => page.id);
  return (
    <section className="pub-sec" aria-labelledby={`${id}-title`}>
      <span className="pub-folio" aria-hidden="true">
        1
      </span>
      <div>
        <h2 id={`${id}-title`}>{t("publication.scope.title")}</h2>
        <p className="muted">{t("publication.scope.help")}</p>
        {!editable ? (
          <p>{t(`publication.scope.mode.${draft.mode}`)}</p>
        ) : (
          <>
            <p id={`${id}-mode`} className="sr-only">
              {t("publication.scope.mode.label")}
            </p>
            <div role="radiogroup" aria-labelledby={`${id}-mode`} className="pub-mode">
              {(["all", "selection"] as const).map((mode) => (
                <label key={mode}>
                  <input
                    type="radio"
                    name={`${id}-mode`}
                    checked={draft.mode === mode}
                    onChange={() => onChange((current) => switchMode(current, mode, ids))}
                  />
                  {t(`publication.scope.mode.${mode}`)}
                </label>
              ))}
            </div>
            {draft.mode === "all" ? (
              <label className="pub-check">
                <input
                  type="checkbox"
                  checked={draft.includeFuture}
                  aria-describedby={`${id}-future`}
                  onChange={(event) => {
                    const includeFuture = event.target.checked;
                    onChange((current) => ({ ...current, includeFuture }));
                  }}
                />
                {t("publication.scope.future")}
              </label>
            ) : (
              <p className="muted">{t("publication.scope.futureSelectionOnlyAll")}</p>
            )}
            {draft.mode === "all" && (
              <p id={`${id}-future`} className="muted">
                {t("publication.scope.futureHelp")}
              </p>
            )}
            <p className="pub-actions">
              <Button onClick={() => onChange((current) => setAll(current, true, ids))}>
                {t("publication.scope.includeAll")}
              </Button>
              <Button onClick={() => onChange((current) => setAll(current, false, ids))}>
                {t("publication.scope.excludeAll")}
              </Button>
            </p>
          </>
        )}
        <Summary record={record} dirty={editable && dirty} live={editable} />
        {editable && <ScopeTree pages={pages} draft={draft} record={record} onChange={onChange} />}
      </div>
    </section>
  );
});
