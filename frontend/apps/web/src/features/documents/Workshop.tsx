// "Atelier": the pages in construction of a document (P2, H-07): add at the end, move, delete.
// The API shows the drafts the caller may see (R1) and decides every write.
import type { components, PrivateApiClient } from "@kimoko/api-private";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { LoadError } from "../session/LoadError";
import { useSession } from "../session/SessionProvider";
import { documentErrorKey } from "./errors";
import { formatPageDate } from "./pageDate";

type Page = components["schemas"]["PageOut"];

// Every draft at once: a reorder names them all (`REORDER_SET_MISMATCH` otherwise).
async function readDrafts(api: PrivateApiClient, documentId: string): Promise<Page[]> {
  const read = async (cursor: string | null) => {
    const { data, error, response } = await api.GET("/api/v1/documents/{document_id}/pages", {
      params: {
        path: { document_id: documentId },
        query: { state: "draft", limit: 200, ...(cursor !== null && { cursor }) },
      },
    });
    if (data === undefined) throw new ApiError(response.status, codeOf(error));
    return data;
  };
  let listing = await read(null);
  const items = [...listing.items];
  while (listing.next_cursor !== null) {
    listing = await read(listing.next_cursor);
    items.push(...listing.items);
  }
  return items;
}

export function Workshop({ documentId }: { documentId: string }) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const queryKey = ["pages", activeOrganizationId, documentId];
  const drafts = useQuery({
    queryKey,
    enabled: activeOrganizationId !== null,
    queryFn: () => readDrafts(api, documentId),
  });
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey });
    await queryClient.invalidateQueries({
      queryKey: ["document", activeOrganizationId, documentId],
    });
  };

  const reorder = useMutation({
    mutationFn: async ({ order }: { order: string[]; moved: Page; position: number }) => {
      const { data, error, response } = await api.POST(
        "/api/v1/documents/{document_id}/pages:reorder",
        { params: { path: { document_id: documentId } }, body: { draft_page_ids: order } },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
    onSuccess: (items) => queryClient.setQueryData(queryKey, items),
    onError: refresh,
  });

  const remove = useMutation({
    // No automatic retry: the second attempt would answer 404 for a page already deleted.
    retry: false,
    mutationFn: async (page: Page) => {
      const path = { page_id: page.id };
      // The list carries no ETag: read the page, and stop if it changed since it was shown.
      const read = await api.GET("/api/v1/pages/{page_id}", { params: { path } });
      if (read.data === undefined) {
        throw new ApiError(read.response.status, codeOf(read.error));
      }
      if (read.data.updated_at !== page.updated_at) throw new ApiError(412, "VERSION_CONFLICT");
      const { error, response } = await api.DELETE("/api/v1/pages/{page_id}", {
        params: { path, header: { "If-Match": read.response.headers.get("ETag") ?? "" } },
      });
      if (!response.ok) throw new ApiError(response.status, codeOf(error));
    },
    onSettled: refresh,
  });

  const items = drafts.data ?? [];
  const busy = reorder.isPending || remove.isPending;
  const failure = reorder.error ?? remove.error;
  const message = failure === null ? null : documentErrorKey(failure);
  const loadError = drafts.error === null ? null : documentErrorKey(drafts.error);
  const nameOf = (page: Page) => page.title || t("pages.untitled");
  const detailsOf = (page: Page) =>
    [
      page.section_label,
      formatPageDate(page.date, i18n.language, (year) => t("pages.date.decadeValue", { year })),
      page.author_label,
    ]
      .filter(Boolean)
      .join(" · ");

  const move = (index: number, offset: -1 | 1) => {
    const target = index + offset;
    const page = items[index];
    if (busy || page === undefined || target < 0 || target >= items.length) return;
    const order = items.map((item) => item.id);
    order.splice(index, 1);
    order.splice(target, 0, page.id);
    remove.reset();
    reorder.mutate({ order, moved: page, position: target + 1 });
  };
  const confirmRemove = (page: Page) => {
    if (busy || !window.confirm(t("pages.confirmDelete", { title: nameOf(page) }))) return;
    reorder.reset();
    remove.mutate(page);
  };

  return (
    <section aria-labelledby="workshop-title">
      <h2 id="workshop-title">{t("pages.workshop")}</h2>
      {drafts.isLoading && <p role="status">{t("auth.loading")}</p>}
      {loadError !== null && (
        <LoadError
          error={drafts.error}
          messageKey={loadError}
          onRetry={() => void drafts.refetch()}
        />
      )}
      {message !== null && <p role="alert">{t(message)}</p>}
      {reorder.isSuccess && (
        <p role="status">
          {t("pages.moved", {
            title: nameOf(reorder.variables.moved),
            position: reorder.variables.position,
          })}
        </p>
      )}
      {drafts.data?.length === 0 && <p>{t("pages.empty")}</p>}
      <ol className="members">
        {items.map((page, index) => (
          <li key={page.id}>
            <p>
              <strong>{nameOf(page)}</strong> <span className="muted">{detailsOf(page)}</span>
            </p>
            <Link
              to="/pages/$pageId"
              params={{ pageId: page.id }}
              aria-label={t("pages.edit", { title: nameOf(page) })}
            >
              {t("pages.editShort")}
            </Link>{" "}
            {/* aria-disabled rather than disabled: a keyboard user keeps the focus. */}
            <button
              type="button"
              aria-disabled={busy || index === 0}
              aria-label={t("pages.moveUp", { title: nameOf(page) })}
              onClick={() => move(index, -1)}
            >
              ↑
            </button>{" "}
            <button
              type="button"
              aria-disabled={busy || index === items.length - 1}
              aria-label={t("pages.moveDown", { title: nameOf(page) })}
              onClick={() => move(index, 1)}
            >
              ↓
            </button>{" "}
            <button
              type="button"
              aria-disabled={busy}
              aria-label={t("pages.delete", { title: nameOf(page) })}
              onClick={() => confirmRemove(page)}
            >
              {t("pages.deleteShort")}
            </button>
          </li>
        ))}
      </ol>
      <AddPageForm documentId={documentId} onAdded={refresh} />
    </section>
  );
}

function AddPageForm({
  documentId,
  onAdded,
}: {
  documentId: string;
  onAdded: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api } = useSession();
  const id = useId();
  const [title, setTitle] = useState("");
  const intent = useIdempotencyKey();
  const add = useMutation({
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/v1/documents/{document_id}/pages", {
        params: { path: { document_id: documentId }, header: { [IDEMPOTENCY_HEADER]: key } },
        body: { title: title.trim(), unsourced_accepted: false },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: async () => {
      setTitle("");
      intent.renew();
      await onAdded();
    },
  });
  const message = add.error === null ? null : documentErrorKey(add.error);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate(intent.key);
  };
  return (
    <form onSubmit={submit}>
      <p className="field">
        <label htmlFor={id}>{t("pages.newTitle")}</label>
        <input
          id={id}
          value={title}
          maxLength={500}
          onChange={(event) => {
            setTitle(event.target.value);
            intent.renew();
          }}
        />
      </p>
      {message !== null && <p role="alert">{t(message)}</p>}
      <button type="submit" disabled={add.isPending}>
        {t("pages.add")}
      </button>
    </form>
  );
}
