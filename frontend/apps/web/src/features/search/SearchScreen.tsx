// "Recherche" (P10, E9.3): full text in the pages the reader may read, and in their own drafts.
// Rights, count and pagination are the API's (INV-4): nothing is filtered or counted here. The
// text searched is page state (the URL): it is never logged nor kept offline (SEC-06, DEP-10).
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { Citation } from "@kimoko/ui";
import { firstFieldError } from "../documents/errors";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { Marked } from "./Marked";
import { formatPassages, snippetSegments } from "./passages";

type Hit = components["schemas"]["SearchHitOut"];

export const SEARCH_STATES = ["archived", "draft", "all"] as const;
export const BLOCK_TYPES = ["text", "image", "pdf", "audio"] as const;

export interface SearchParams {
  q: string;
  document?: string | undefined;
  from?: string | undefined;
  to?: string | undefined;
  type?: (typeof BLOCK_TYPES)[number] | undefined;
  state: (typeof SEARCH_STATES)[number];
}

/** What the URL holds: every part is optional (the menu link carries none). */
export type SearchInUrl = { [K in keyof SearchParams]?: SearchParams[K] | undefined };

class SearchError extends ApiError {
  constructor(
    status: number,
    code: string | null,
    readonly field: string | null,
  ) {
    super(status, code);
  }
}

const FIELDS = ["q", "from", "to", "type", "state", "document_id"];

export function SearchScreen({ params }: { params: SearchParams }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(params);
  const asked = params.q.trim() !== "";
  const key = ["search", activeOrganizationId, params];

  const documents = useQuery({
    queryKey: ["search-documents", activeOrganizationId],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, response, error } = await api.GET("/api/v1/documents", {
        params: { query: { mine: false, sort: "title" } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
  });

  const results = useInfiniteQuery({
    queryKey: key,
    enabled: activeOrganizationId !== null && asked,
    // A cursor is tied to the search and to the reader: it is never reused nor kept.
    initialPageParam: null as string | null,
    gcTime: 0,
    retry: false,
    queryFn: async ({ pageParam }) => {
      const { data, error, response } = await api.GET("/api/v1/search", {
        params: {
          query: {
            q: params.q.trim(),
            state: params.state,
            ...(params.document !== undefined && { document_id: params.document }),
            ...(params.from !== undefined && { from: params.from }),
            ...(params.to !== undefined && { to: params.to }),
            ...(params.type !== undefined && { type: params.type }),
            ...(pageParam !== null && { cursor: pageParam }),
          },
        },
      });
      if (data === undefined) {
        const { field } = firstFieldError(error);
        throw new SearchError(response.status, codeOf(error), field);
      }
      return data;
    },
    getNextPageParam: (page) => page.next_cursor,
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next: SearchParams = { ...draft, q: draft.q.trim() };
    void navigate({ to: "/search", search: clean(next) });
  };
  const items = results.data?.pages.flatMap((page) => page.items);
  const estimate = results.data?.pages[0]?.total_estimate;
  const nextFailed = results.isFetchNextPageError;
  const restart = () => {
    void queryClient.resetQueries({ queryKey: key });
  };

  const error = results.error;
  const field = error instanceof SearchError && error.field !== null ? error.field : null;
  const message =
    error instanceof ApiError && error.code === "INVALID_CURSOR"
      ? "search.errors.INVALID_CURSOR"
      : error instanceof ApiError && error.status === 422
        ? `search.errors.field.${field !== null && FIELDS.includes(field) ? field : "generic"}`
        : error instanceof ApiError && error.code === "MFA_REQUIRED"
          ? null
          : nextFailed
            ? "search.moreFailed"
            : "search.loadFailed";
  const failure = results.isError && message !== null && (
    <div role="alert">
      <p>{t(message)}</p>
      {error instanceof ApiError && error.code === "INVALID_CURSOR" ? (
        <Button onClick={restart}>{t("search.restart")}</Button>
      ) : (
        error instanceof ApiError &&
        error.status >= 500 && (
          <Button onClick={() => void results.refetch()}>{t("session.retry")}</Button>
        )
      )}
    </div>
  );

  return (
    <section className="register-screen" aria-labelledby="search-title">
      <div className="register-top">
        <ScreenTitle id="search-title" title={t("search.title")} />
      </div>
      <form role="search" className="register-filters" onSubmit={submit}>
        <div className="register-search">
          <label>
            {t("search.fields.q")}
            <input
              type="search"
              value={draft.q}
              maxLength={200}
              onChange={(event) => setDraft({ ...draft, q: event.target.value })}
            />
          </label>
          <Button type="submit">{t("search.submit")}</Button>
        </div>
        <label>
          {t("search.fields.document")}
          <select
            value={draft.document ?? ""}
            onChange={(event) => setDraft({ ...draft, document: event.target.value || undefined })}
          >
            <option value="">{t("search.anyDocument")}</option>
            {documents.data?.map((document) => (
              <option key={document.id} value={document.id}>
                {document.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("search.fields.from")}
          <input
            type="date"
            value={draft.from ?? ""}
            onChange={(event) => setDraft({ ...draft, from: event.target.value || undefined })}
          />
        </label>
        <label>
          {t("search.fields.to")}
          <input
            type="date"
            value={draft.to ?? ""}
            onChange={(event) => setDraft({ ...draft, to: event.target.value || undefined })}
          />
        </label>
        <label>
          {t("search.fields.type")}
          <select
            value={draft.type ?? ""}
            onChange={(event) =>
              setDraft({
                ...draft,
                type: BLOCK_TYPES.find((type) => type === event.target.value),
              })
            }
          >
            <option value="">{t("search.anyType")}</option>
            {BLOCK_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`blocks.types.${type}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("search.fields.state")}
          <select
            value={draft.state}
            onChange={(event) =>
              setDraft({
                ...draft,
                state: SEARCH_STATES.find((state) => state === event.target.value) ?? "archived",
              })
            }
          >
            {SEARCH_STATES.map((state) => (
              <option key={state} value={state}>
                {t(`search.states.${state}`)}
              </option>
            ))}
          </select>
        </label>
      </form>
      {!asked && <p className="register-note">{t("search.hint")}</p>}
      {results.isLoading && <p role="status">{t("search.loading")}</p>}
      {!nextFailed && failure}
      {estimate !== undefined && (
        <p role="status" className="register-note">
          {items?.length === 0 ? t("search.none") : t("search.estimate", { count: estimate })}
        </p>
      )}
      {items !== undefined && items.length === 0 && (
        <div className="register-empty">
          <p>{t("search.noMatch")}</p>
        </div>
      )}
      {items !== undefined && items.length > 0 && (
        <ul className="register search-results" aria-label={t("search.results")}>
          {items.map((hit) => (
            <HitItem key={hit.page_id} hit={hit} />
          ))}
        </ul>
      )}
      {nextFailed && failure}
      {results.hasNextPage && !nextFailed && (
        <p className="register-more">
          <Button
            aria-disabled={results.isFetchingNextPage}
            onClick={() => {
              if (!results.isFetchingNextPage) void results.fetchNextPage();
            }}
          >
            {t(results.isFetchingNextPage ? "search.moreLoading" : "search.more")}
          </Button>
        </p>
      )}
    </section>
  );
}

const passagesOf = (hit: Hit) => {
  const hl = formatPassages(hit.highlights);
  return hl === undefined ? {} : { hl };
};

function HitItem({ hit }: { hit: Hit }) {
  const { t } = useTranslation();
  const draft = hit.page_state === "draft";
  const where = draft ? t("search.draft") : t("search.pageNumber", { number: hit.page_number });
  return (
    <li>
      <div className="register-entry">
        <Link to="/pages/$pageId" params={{ pageId: hit.page_id }} search={passagesOf(hit)}>
          <span>{hit.document.title}</span> · {where}
          {hit.page_title !== "" && <> · {hit.page_title}</>}
        </Link>
        <p className="search-snippet">
          <Marked segments={snippetSegments(hit.snippet)} />
        </p>
        {!draft && hit.citation !== null && <Citation identifier={hit.citation.text} />}
      </div>
    </li>
  );
}

/** Search parameters without empty values, for the URL. */
export function clean(params: SearchParams): Record<string, string> {
  const entries = Object.entries(params).filter(
    ([, value]) => typeof value === "string" && value !== "",
  );
  return Object.fromEntries(entries);
}
