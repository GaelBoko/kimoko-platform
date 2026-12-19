// "Mes documents" (P1): my documents, or every document I may read. Rights, filters and sort
// are applied by the API, in the query (INV-4): nothing is filtered here.
import type { components } from "@kimoko/api-private";
import { Button, buttonVariants, SealBadge } from "@kimoko/ui";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { CreateDocumentForm } from "./CreateDocumentForm";
import { documentErrorKey } from "./errors";
import { dateFormat } from "../../dateFormat";

type Document = components["schemas"]["DocumentOut"];

const STATES = ["in_construction", "archived", "sealed"] as const;
const SORTS = ["updated", "created", "title"] as const;

export function DocumentsScreen() {
  const { t } = useTranslation();
  const { api, me, activeOrganizationId } = useSession();
  const [filters, setFilters] = useState({ mine: true, state: "", sort: "updated", q: "" });
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);
  // Once opened, the form stays mounted so that closing it loses nothing typed.
  const [opened, setOpened] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const searchField = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  // Number of lines shown when more were asked for.
  const asked = useRef<number | null>(null);
  useEffect(() => {
    if (creating) panel.current?.querySelector("input")?.focus();
  }, [creating]);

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
  const nextFailed = documents.isFetchNextPageError;
  // A button that leaves the screen must not take the keyboard focus with it.
  useEffect(() => {
    if (asked.current === null || document.activeElement !== document.body) return;
    if (nextFailed) bottom.current?.querySelector("button")?.focus();
    else if ((items?.length ?? 0) > asked.current) {
      list.current?.querySelectorAll("a")[asked.current]?.focus();
      asked.current = null;
    }
  });
  const loadMore = () => {
    asked.current = items?.length ?? 0;
    void documents.fetchNextPage();
  };

  if (me.data?.memberships.length === 0) {
    return (
      <section className="register-screen" aria-labelledby="documents-title">
        <ScreenTitle id="documents-title" title={t("documents.title")} />
        <p className="register-empty">{t("session.noMembership")}</p>
      </section>
    );
  }

  const key = documents.isError ? documentErrorKey(documents.error) : null;
  const message =
    key === "documents.errors.FORBIDDEN_ACTION"
      ? "documents.forbidden"
      : key === "documents.errors.generic"
        ? nextFailed
          ? "documents.moreFailed"
          : "documents.loadFailed"
        : key;
  // A failed next page is told under the list, which stays; any other failure above it.
  const failure = message !== null && (
    <LoadError
      error={documents.error}
      messageKey={message}
      onRetry={() => (nextFailed ? loadMore() : void documents.refetch())}
    />
  );
  const filtered = filters.q !== "" || filters.state !== "";
  const submitSearch = (event: FormEvent) => {
    event.preventDefault();
    setFilters((current) => ({ ...current, q: search.trim() }));
  };
  const clearFilters = () => {
    searchField.current?.focus();
    setSearch("");
    setFilters((current) => ({ ...current, q: "", state: "" }));
  };

  return (
    <section className="register-screen" aria-labelledby="documents-title">
      <div className="register-top">
        <ScreenTitle id="documents-title" title={t("documents.title")} />
        <Button
          variant={creating ? "outline" : "primary"}
          aria-expanded={creating}
          aria-controls={opened ? panelId : undefined}
          onClick={() => {
            setOpened(true);
            setCreating(!creating);
          }}
        >
          {t(creating ? "documents.create.close" : "documents.create.open")}
        </Button>
        <Link to="/imports/new" className={buttonVariants({ variant: "outline" })}>
          {t("imports.open")}
        </Link>
      </div>
      {opened && (
        <div id={panelId} ref={panel} hidden={!creating}>
          <CreateDocumentForm />
        </div>
      )}
      <form role="search" className="register-filters" onSubmit={submitSearch}>
        <div className="register-search">
          <label>
            {t("documents.filters.search")}
            <input
              ref={searchField}
              type="search"
              value={search}
              maxLength={200}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <Button type="submit">{t("documents.filters.submit")}</Button>
        </div>
        <label>
          {t("documents.filters.scope")}
          <select
            value={filters.mine ? "mine" : "all"}
            onChange={(event) => setFilters({ ...filters, mine: event.target.value === "mine" })}
          >
            <option value="mine">{t("documents.filters.mine")}</option>
            <option value="all">{t("documents.filters.all")}</option>
          </select>
        </label>
        <label>
          {t("documents.filters.state")}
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
        <label className="register-sort">
          {t("documents.filters.sort")}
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
      </form>
      {documents.isLoading && <Loading />}
      {!nextFailed && failure}
      {items?.length === 0 && (
        <div className="register-empty">
          <p>
            {t(
              filtered
                ? "documents.noMatch"
                : filters.mine
                  ? "documents.emptyMine"
                  : "documents.empty",
            )}
          </p>
          {filtered && <Button onClick={clearFilters}>{t("documents.clearFilters")}</Button>}
        </div>
      )}
      {items !== undefined && items.length > 0 && (
        <ul className="register" ref={list}>
          {items.map((document) => (
            <DocumentItem
              key={document.id}
              document={document}
              byCreation={filters.sort === "created"}
              // In "my documents" every line is mine: saying so would tell nothing.
              sayAuthor={!filters.mine && document.author_id === me.data?.id}
            />
          ))}
        </ul>
      )}
      {nextFailed && <div ref={bottom}>{failure}</div>}
      {documents.hasNextPage && !nextFailed && (
        <p className="register-more">
          <Button
            // `aria-disabled` keeps the keyboard focus on the button while it loads.
            aria-disabled={documents.isFetchingNextPage}
            onClick={() => {
              if (!documents.isFetchingNextPage) loadMore();
            }}
          >
            {t(documents.isFetchingNextPage ? "documents.moreLoading" : "documents.more")}
          </Button>
        </p>
      )}
    </section>
  );
}

function Loading() {
  const { t } = useTranslation();
  return (
    <>
      <p className="sr-only" role="status">
        {t("documents.loading")}
      </p>
      <ul className="register register-ghost" aria-hidden="true">
        {[0, 1, 2].map((line) => (
          <li key={line}>
            <div className="register-folio">
              <span />
            </div>
            <div className="register-entry">
              <span />
              <span />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function DocumentItem({
  document,
  byCreation,
  sayAuthor,
}: {
  document: Document;
  byCreation: boolean;
  sayAuthor: boolean;
}) {
  const { t, i18n } = useTranslation();
  // The date in the margin is the one the list is sorted by, otherwise the order looks wrong.
  const iso = byCreation ? document.created_at : document.updated_at;
  const date = new Date(iso);
  const parts = dateFormat(i18n.language, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).formatToParts(date);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((candidate) => candidate.type === type)?.value;
  const spoken = dateFormat(i18n.language, { dateStyle: "long" }).format(date);
  const sealed = document.state === "sealed";
  return (
    <li>
      <div className="register-folio">
        <time dateTime={iso}>
          <span className="sr-only">
            {t(byCreation ? "documents.created" : "documents.updated", { date: spoken })}
          </span>
          <span aria-hidden="true">
            <b>{part("day")}</b>
            {part("month")}
            {date.getFullYear() !== new Date().getFullYear() && <small>{part("year")}</small>}
          </span>
        </time>
      </div>
      <div className="register-entry">
        <Link to="/documents/$documentId" params={{ documentId: document.id }}>
          <span lang={document.language}>{document.title}</span>
        </Link>
        <p>
          <span
            className={
              document.state === "in_construction"
                ? "register-state"
                : "register-state register-state-fixed"
            }
          >
            {sealed ? <SealBadge /> : t(`documents.state.${document.state}`)}
          </span>
          {document.doc_type !== null && <span>{document.doc_type}</span>}
          {document.internal_visibility === "restricted" && (
            <span>{t("documents.visibility.restricted")}</span>
          )}
          {document.is_institutional && <span>{t("documents.institutional")}</span>}
          {sayAuthor && <span>{t("documents.youAreAuthor")}</span>}
        </p>
      </div>
    </li>
  );
}
