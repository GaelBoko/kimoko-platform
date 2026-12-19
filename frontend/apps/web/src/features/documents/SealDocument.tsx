// "Sceller le document" (P6, E8.1): definitive. After it no page can be added, an erratum
// included (INV-10, DOM-09). The confirmation is typed — « SCELLER » and the slug of the document —
// and the server checks it again. Never offered offline (CLAUDE.md §10.1).
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { Button } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useOnline } from "../imports/useOnline";
import { useSession } from "../session/SessionProvider";

/** Refusal of the seal; `draftPageIds` lists the pages that stand in the way (409). */
class SealRefusal extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly draftPageIds: string[] = [],
  ) {
    super(status, code);
  }
}

export const SEAL_ERRORS = [
  "SEAL_CONFIRMATION_INVALID",
  "DRAFT_PAGES_REMAIN",
  "NO_ARCHIVED_PAGE",
  "IMPORT_IN_PROGRESS",
  "DOCUMENT_SEALED",
  "FORBIDDEN_ACTION",
] as const;

/** What has to be typed: the word, a space, the slug of the document. */
export const sealPhrase = (slug: string) => `SCELLER ${slug}`;

function errorKey(error: unknown): string {
  const code = error instanceof ApiError ? error.code : null;
  if (code !== null && (SEAL_ERRORS as readonly string[]).includes(code)) {
    return `sealDocument.errors.${code}`;
  }
  // A document that is not found, or not mine, answers 404 (INV-5).
  return error instanceof ApiError && error.status === 404
    ? "sealDocument.errors.NOT_FOUND"
    : "sealDocument.errors.generic";
}

export function SealDocument({ documentId, slug }: { documentId: string; slug: string }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const online = useOnline();
  const id = useId();
  const opener = useRef<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const intent = useIdempotencyKey();
  const phrase = sealPhrase(slug);
  const matches = typed === phrase;

  const seal = useMutation({
    retry: false,
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/v1/documents/{document_id}/seal", {
        params: { path: { document_id: documentId }, header: { [IDEMPOTENCY_HEADER]: key } },
        body: { confirmation: typed },
      });
      if (data === undefined) {
        const ids = (error as { draft_page_ids?: unknown } | undefined)?.draft_page_ids;
        throw new SealRefusal(
          response.status,
          codeOf(error),
          Array.isArray(ids)
            ? ids.filter((value): value is string => typeof value === "string")
            : [],
        );
      }
      return data;
    },
    onSuccess: async () => {
      setOpen(false);
      // The document says `sealed`; its pages and rights are read again.
      await queryClient.invalidateQueries({
        queryKey: ["document", activeOrganizationId, documentId],
      });
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
  const refusal = seal.error instanceof SealRefusal ? seal.error : null;

  const close = (next: boolean) => {
    setOpen(next);
    if (!next) {
      setTyped("");
      seal.reset();
      intent.renew();
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled keeps the focus on the button: the guard replaces `disabled`.
    if (!online || !matches || seal.isPending) return;
    seal.mutate(intent.key);
  };

  return (
    <>
      <Button
        ref={opener}
        aria-disabled={!online}
        onClick={() => {
          if (online) setOpen(true);
        }}
      >
        {t("sealDocument.open")}
      </Button>
      {!online && (
        <span role="status" className="import-offline">
          {t("sealDocument.offline")}
        </span>
      )}
      <AlertDialog.Root open={open} onOpenChange={close}>
        <AlertDialog.Portal>
          <AlertDialog.Overlay className="confirm-overlay" />
          <AlertDialog.Content
            className="confirm-dialog"
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              opener.current?.focus();
            }}
          >
            <AlertDialog.Title asChild>
              <h2>{t("sealDocument.title")}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description>{t("sealDocument.warning")}</AlertDialog.Description>
            <form onSubmit={submit}>
              <p className="field">
                <label htmlFor={`${id}-phrase`}>{t("sealDocument.type", { phrase })}</label>
                <input
                  id={`${id}-phrase`}
                  type="text"
                  autoComplete="off"
                  autoCapitalize="off"
                  spellCheck={false}
                  value={typed}
                  onChange={(event) => {
                    setTyped(event.target.value);
                    // Another confirmation is another request: the same key would be refused.
                    intent.renew();
                    seal.reset();
                  }}
                />
              </p>
              {seal.isError && (
                <div role="alert" className="import-refusal">
                  <p>{t(errorKey(seal.error))}</p>
                  {refusal !== null && refusal.draftPageIds.length > 0 && (
                    <ul aria-label={t("sealDocument.drafts")}>
                      {refusal.draftPageIds.map((pageId, position) => (
                        <li key={pageId}>
                          <Link to="/pages/$pageId" params={{ pageId }}>
                            {t("sealDocument.draft", { number: position + 1 })}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              <div>
                <AlertDialog.Cancel asChild>
                  <Button type="button">{t("dialog.cancel")}</Button>
                </AlertDialog.Cancel>
                <Button type="submit" variant="primary" aria-disabled={!matches || seal.isPending}>
                  {t("sealDocument.confirm")}
                </Button>
              </div>
            </form>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      </AlertDialog.Root>
    </>
  );
}
