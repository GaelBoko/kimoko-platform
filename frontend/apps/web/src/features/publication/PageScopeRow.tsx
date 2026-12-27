// One archived page of the scope: its folio in the margin (struck through when left out, dashed
// underline when only some blocks go), its box, and its blocks on demand when `detailed`.
import { Button } from "@kimoko/ui";
import { useQueryClient } from "@tanstack/react-query";
import { memo, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useSession } from "../session/SessionProvider";
import { BlockScopeRow } from "./BlockScopeRow";
import { FORCED_OUT } from "./constants";
import { type ArchivedPage, type Block, pageBlocksQuery, usePageBlocks } from "./queries";
import { pageBox, type ScopeDraft, type ScopeUpdate, toggleBlock, togglePage } from "./scope";

const includableOf = (blocks: Block[]) =>
  blocks.filter((block) => !FORCED_OUT.includes(block.sensitivity)).map((block) => block.id);

// Memoized: a keystroke elsewhere in the form does not draw the tree again.
export const PageScopeRow = memo(function PageScopeRow({
  page,
  draft,
  partial,
  detailed,
  onChange,
}: {
  page: ArchivedPage;
  draft: ScopeDraft;
  /** The server says only some blocks of this page go (`resolved_scope`). */
  partial: boolean;
  /** Its blocks can be opened: in a selection, or when the saved request leaves some out. */
  detailed: boolean;
  onChange: (update: ScopeUpdate) => void;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const box = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  // Read when opened only; until then a page saved with blocks left out says so from the
  // server's answer (`partial`).
  const blocks = usePageBlocks(page.id, detailed && open);
  const includable = blocks.data === undefined ? null : includableOf(blocks.data);
  const state = pageBox(draft, page.id, includable, partial);

  const toggle = () => {
    const include = state !== "checked";
    if (state !== "mixed" || includable !== null) {
      onChange((current) => togglePage(current, page.id, include, includable ?? []));
      return;
    }
    // A page partly in, never opened: its blocks say which to take back in.
    void queryClient
      .fetchQuery(pageBlocksQuery(api, activeOrganizationId, page.id))
      .then(includableOf, () => [])
      .then((ids) => onChange((current) => togglePage(current, page.id, include, ids)));
  };

  // A native box has no "mixed" attribute: the property says it (spec §A.12).
  useEffect(() => {
    if (box.current !== null) box.current.indeterminate = state === "mixed";
  }, [state]);

  const number = page.number ?? 0;
  return (
    <li>
      <fieldset className="pub-page">
        <legend className="sr-only">
          {t("publication.scope.page", { number, title: page.title })}
        </legend>
        <span
          aria-hidden="true"
          className={
            state === "unchecked"
              ? "pub-fol pub-fol-out"
              : state === "mixed"
                ? "pub-fol pub-fol-mixed"
                : "pub-fol"
          }
        >
          {number}
        </span>
        <label className="pub-row">
          <input ref={box} type="checkbox" checked={state !== "unchecked"} onChange={toggle} />
          <span>
            {page.title}
            {state === "unchecked" && (
              <span className="muted"> {t("publication.scope.pageExcluded")}</span>
            )}
          </span>
        </label>
        {detailed && (
          <Button
            variant="link"
            aria-expanded={open}
            aria-controls={open ? `${id}-blocks` : undefined}
            onClick={() => setOpen(!open)}
          >
            {blocks.data === undefined
              ? t("publication.scope.blocks")
              : t("publication.scope.blocksCount", { count: blocks.data.length })}
          </Button>
        )}
      </fieldset>
      {detailed && open && (
        <ul id={`${id}-blocks`} className="pub-blocks">
          {blocks.isPending && <li role="status">{t("publication.loading")}</li>}
          {blocks.isError && <li role="alert">{t("publication.error.load")}</li>}
          {blocks.data?.map((block) => (
            <BlockScopeRow
              key={block.id}
              block={block}
              folio={`${number}.${block.position}`}
              included={state !== "unchecked" && !draft.excludedBlocks.includes(block.id)}
              onToggle={(include) =>
                onChange((current) =>
                  toggleBlock(current, page.id, block.id, include, includable ?? []),
                )
              }
            />
          ))}
        </ul>
      )}
    </li>
  );
});
