// "Mes documents" (P1): my documents, or every document I may read. Rights, filters and sort
// are applied by the API, in the query (INV-4): nothing is filtered here.
import type { components } from "@kimoko/api-private";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { CreateDocumentForm } from "./CreateDocumentForm";
import { documentErrorKey } from "./errors";

type Document = components["schemas"]["DocumentOut"];

const STATES = ["in_construction", "archived", "sealed"] as const;
const SORTS = ["updated", "created", "title"] as const;

export function DocumentsScreen() {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const [filters, setFilters] = useState({ mine: true, state: "", sort: "updated", q: "" });
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);

  const documents = useInfiniteQuery({
    queryKey: ["documents", activeOrganizationId, filters],
    enabled: activeOrganizationId !== null,
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam }) => {
      const { mine, state, sort, q } = filters;
      const { data, error, response } = await api.GET("/api/v1/documents", {
        params: {
          query: {
            mine,
            sort,
            ...(state !== "" && { state }),
            ...(q !== "" && { q }),
            ...(pageParam !== null && { cursor: pageParam }),
          },
        },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    getNextPageParam: (page) => page.next_cursor,
  });
  const items = documents.data?.pages.flatMap((page) => page.items);
  const error = documents.isError ? documentErrorKey(documents.error) : null;
  const submitSearch = (event: FormEvent) => {
    event.preventDefault();
    setFilters((current) => ({ ...current, q: search.trim() }));
  };

  return (
    <section aria-labelledby="documents-title">
      <ScreenTitle id="documents-title" title={t("documents.title")} />
      <button type="button" aria-expanded={creating} onClick={() => setCreating(!creating)}>
        {t("documents.create.open")}
      </button>
      {creating && <CreateDocumentForm />}
      <form role="search" className="filters" onSubmit={submitSearch}>
        <label>
          {t("documents.filters.scope")}{" "}
          <select
            value={filters.mine ? "mine" : "all"}
            onChange={(event) => setFilters({ ...filters, mine: event.target.value === "mine" })}
          >
            <option value="mine">{t("documents.filters.mine")}</option>
            <option value="all">{t("documents.filters.all")}</option>
          </select>
        </label>
        <label>
          {t("documents.filters.state")}{" "}
          <select
            value={filters.state}
            onChange={(event) => setFilters({ ...filters, state: event.target.value })}
          >
            <option value="">{t("documents.filters.anyState")}</option>
            {STATES.map((state) => (
              <option key={state} value={state}>
                {t(`documents.state.${state}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("documents.filters.sort")}{" "}
          <select
            value={filters.sort}
            onChange={(event) => setFilters({ ...filters, sort: event.target.value })}
          >
            {SORTS.map((sort) => (
              <option key={sort} value={sort}>
                {t(`documents.sort.${sort}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("documents.filters.search")}{" "}
          <input
            type="search"
            value={search}
            maxLength={200}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <button type="submit">{t("documents.filters.submit")}</button>
      </form>
      {documents.isLoading && <p role="status">{t("auth.loading")}</p>}
      {error !== null && (
        <LoadError
          error={documents.error}
          messageKey={error}
          // Only a failed next page asks for it again; any other failure reads the list again.
          onRetry={() =>
            void (documents.isFetchNextPageError ? documents.fetchNextPage() : documents.refetch())
          }
        />
      )}
      {items?.length === 0 && (
        <p>
          {t(filters.q === "" && filters.state === "" ? "documents.empty" : "documents.noMatch")}
        </p>
      )}
      {items !== undefined && items.length > 0 && (
        <ul className="members">
          {items.map((document) => (
            <DocumentItem key={document.id} document={document} />
          ))}
        </ul>
      )}
      {documents.hasNextPage && (
        <button
          type="button"
          disabled={documents.isFetchingNextPage}
          onClick={() => void documents.fetchNextPage()}
        >
          {t("documents.more")}
        </button>
      )}
    </section>
  );
}

function DocumentItem({ document }: { document: Document }) {
  const { t, i18n } = useTranslation();
  const { me } = useSession();
  const updated = new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium" }).format(
    new Date(document.updated_at),
  );
  return (
    <li>
      <p>
        <Link to="/documents/$documentId" params={{ documentId: document.id }}>
          <strong>{document.title}</strong>
        </Link>
      </p>
      <p className="muted">
        {[
          t(`documents.state.${document.state}`),
          t(`documents.visibility.${document.internal_visibility}`),
          document.author_id === me.data?.id ? t("documents.youAreAuthor") : null,
          document.is_institutional ? t("documents.institutional") : null,
          t("documents.updated", { date: updated }),
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
    </li>
  );
}
