// The archived pages of the document, folded beyond ten.
import { Button } from "@kimoko/ui";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FOLD_AFTER, FOLDED_SHOWN } from "./constants";
import { PageScopeRow } from "./PageScopeRow";
import type { ArchivedPage, RequestRecord } from "./queries";
import { leavesBlocksOut, type ScopeDraft, type ScopeUpdate } from "./scope";

export function ScopeTree({
  pages,
  draft,
  record,
  onChange,
}: {
  pages: ArchivedPage[];
  draft: ScopeDraft;
  record: RequestRecord | undefined;
  onChange: (update: ScopeUpdate) => void;
}) {
  const { t } = useTranslation();
  const [unfolded, setUnfolded] = useState(pages.length <= FOLD_AFTER);
  const shown = unfolded ? pages : pages.slice(0, FOLDED_SHOWN);
  const partial = new Set(
    (record?.resolved_scope?.pages ?? [])
      .filter((page) => page.blocks !== "all")
      .map((page) => page.page_id),
  );
  const detailed = draft.mode === "selection" || (record !== undefined && leavesBlocksOut(record));
  return (
    <>
      <ul className="pub-tree" aria-label={t("publication.scope.pages")}>
        {shown.map((page) => (
          <PageScopeRow
            key={page.id}
            page={page}
            draft={draft}
            partial={partial.has(page.id)}
            detailed={detailed}
            onChange={onChange}
          />
        ))}
      </ul>
      {!unfolded && (
        <p className="pub-fold">
          <span className="muted">
            {t("publication.scope.collapsedHint", { count: pages.length - shown.length })}
          </span>
          <Button variant="link" onClick={() => setUnfolded(true)}>
            {t("publication.scope.expandAll")}
          </Button>
        </p>
      )}
    </>
  );
}
