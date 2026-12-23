// One route per screen (ARCHITECTURE.md §16.2). Code-based route tree: the frame (Workspace)
// is the root, each screen renders in its outlet.
import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
} from "@tanstack/react-router";

import { useMemo } from "react";

import { DocumentsScreen } from "../features/documents/DocumentsScreen";
import { parsePassages } from "../features/search/passages";
import type { SearchInUrl } from "../features/search/SearchScreen";
import { HomeScreen } from "../features/session/HomeScreen";
import { NotFoundScreen } from "../features/session/NotFoundScreen";
import { Workspace } from "../features/session/Workspace";

const rootRoute = createRootRoute({
  component: Workspace,
  notFoundComponent: NotFoundScreen,
});

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: HomeScreen,
});
const membersRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/members",
  // Screens other than "Mes documents" (the entry point) load on demand: a smaller first bundle.
  component: lazyRouteComponent(() => import("../features/session/MembersRoute"), "MembersRoute"),
});
const policiesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/publication-policies",
  component: lazyRouteComponent(() => import("../features/session/PoliciesRoute"), "PoliciesRoute"),
});
const documentsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents",
  component: DocumentsScreen,
});
const DocumentScreen = lazyRouteComponent(
  () => import("../features/documents/DocumentScreen"),
  "DocumentScreen",
);
const TimelineScreen = lazyRouteComponent(
  () => import("../features/documents/TimelineScreen"),
  "TimelineScreen",
);
const PageEditor = lazyRouteComponent(
  () => import("../features/documents/PageEditor"),
  "PageEditor",
);

const documentRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents/$documentId",
  component: function DocumentRoute() {
    const { documentId } = documentRoute.useParams();
    return <DocumentScreen key={documentId} documentId={documentId} />;
  },
});

const timelineRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents/$documentId/timeline",
  component: function TimelineRoute() {
    const { documentId } = timelineRoute.useParams();
    return <TimelineScreen key={documentId} documentId={documentId} />;
  },
});

const PublicationScreen = lazyRouteComponent(
  () => import("../features/publication/PublicationScreen"),
  "PublicationScreen",
);
// `?request=<id>`: an existing request; without it, a new one (created at the first save).
const publicationRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents/$documentId/publication",
  validateSearch: (search: Record<string, unknown>): { request?: string } =>
    typeof search.request === "string" && search.request !== "" ? { request: search.request } : {},
  component: function PublicationRoute() {
    const { documentId } = publicationRoute.useParams();
    const { request } = publicationRoute.useSearch();
    // Keyed by document only: the first save puts the new request in the URL without starting
    // the screen again; the screen starts again itself when the URL names another request.
    return <PublicationScreen key={documentId} documentId={documentId} requestId={request} />;
  },
});

const pageRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/pages/$pageId",
  // `hl`: words found by a search (`<block>:<start>-<end>,…`), E9.3.
  validateSearch: (search: Record<string, unknown>): { hl?: string } =>
    typeof search.hl === "string" && search.hl !== "" ? { hl: search.hl } : {},
  component: function PageRoute() {
    const { pageId } = pageRoute.useParams();
    const { hl } = pageRoute.useSearch();
    // The URL says what to mark: the list is rebuilt only when it changes.
    const passages = useMemo(() => parsePassages(hl), [hl]);
    return <PageEditor key={pageId} pageId={pageId} passages={passages} />;
  },
});

const SearchScreen = lazyRouteComponent(
  () => import("../features/search/SearchScreen"),
  "SearchScreen",
);
const states = ["archived", "draft", "all"] as const;
const types = ["text", "image", "pdf", "audio"] as const;
const text = (value: unknown) => (typeof value === "string" && value !== "" ? value : undefined);
const searchRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/search",
  validateSearch: (search: Record<string, unknown>): SearchInUrl => ({
    q: text(search.q),
    document: text(search.document),
    from: text(search.from),
    to: text(search.to),
    type: types.find((type) => type === search.type),
    state: states.find((state) => state === search.state),
  }),
  component: function SearchRoute() {
    const { q = "", state = "archived", ...others } = searchRoute.useSearch();
    const params = { q, state, ...others };
    // A new search starts again: nothing of the previous one (cursor included) is kept.
    return <SearchScreen key={JSON.stringify(params)} params={params} />;
  },
});

const ImportScreen = lazyRouteComponent(
  () => import("../features/imports/ImportScreen"),
  "ImportScreen",
);
const ImportStart = lazyRouteComponent(
  () => import("../features/imports/ImportStart"),
  "ImportStart",
);

// `/imports/new` (a new document) or `/imports/new?document=<id>` (added to the end of one).
const importStartRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/imports/new",
  validateSearch: (search: Record<string, unknown>): { document?: string } =>
    typeof search.document === "string" && search.document !== ""
      ? { document: search.document }
      : {},
  component: function ImportStartRoute() {
    const { document } = importStartRoute.useSearch();
    return <ImportStart key={document ?? "new"} documentId={document} />;
  },
});

const importRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/imports/$importId",
  component: function ImportRoute() {
    const { importId } = importRoute.useParams();
    return <ImportScreen key={importId} importId={importId} />;
  },
});

const routeTree = rootRoute.addChildren([
  homeRoute,
  membersRoute,
  policiesRoute,
  documentsRoute,
  documentRoute,
  timelineRoute,
  publicationRoute,
  pageRoute,
  searchRoute,
  importStartRoute,
  importRoute,
]);

export const createAppRouter = () => createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
